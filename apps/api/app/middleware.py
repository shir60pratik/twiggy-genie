"""Pure-ASGI middleware: security headers and in-process rate limiting."""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict, deque

from starlette.types import ASGIApp, Receive, Scope, Send

from .config import settings


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                existing = {k.lower() for k, _ in headers}
                for k, v in (
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                ):
                    if k not in existing:
                        headers.append((k, v))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


class RateLimitMiddleware:
    """Per-client-IP fixed-window limiter (in memory, single process).

    Good enough for a single API instance (the documented deployment); use a shared Redis store
    when scaling horizontally. Health checks and CORS preflights are exempt.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_gc = time.monotonic()

    @staticmethod
    def _policy(path: str, method: str) -> tuple[str, int] | None:
        if method == "OPTIONS" or path in ("/health", "/api/health"):
            return None
        if path == "/api/eval/token":
            return "eval", settings.EVAL_RATE_LIMIT_PER_MINUTE
        if path.startswith("/api/auth"):
            return "auth", settings.AUTH_RATE_LIMIT_PER_MINUTE
        if path.startswith("/api/genie"):
            return "genie", settings.GENIE_RATE_LIMIT_PER_MINUTE
        if path.startswith("/api/orders") and path.endswith("/events"):
            return "sse", 120
        return "api", settings.RATE_LIMIT_PER_MINUTE

    def _client(self, scope: Scope) -> str:
        for k, v in scope.get("headers") or []:
            if k == b"x-forwarded-for":
                return v.decode("latin-1").split(",")[0].strip()[:64] or "unknown"
        client = scope.get("client")
        return client[0] if client else "unknown"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not settings.RATE_LIMIT_ENABLED:
            await self.app(scope, receive, send)
            return
        policy = self._policy(scope.get("path", ""), scope.get("method", "GET"))
        if policy is None:
            await self.app(scope, receive, send)
            return
        bucket, limit = policy
        key = (bucket, self._client(scope))
        now = time.monotonic()
        retry_after = 0
        with self._lock:
            if now - self._last_gc > 300:
                self._last_gc = now
                for k in list(self._events):
                    dq = self._events[k]
                    while dq and dq[0] <= now - 60:
                        dq.popleft()
                    if not dq:
                        del self._events[k]
            dq = self._events[key]
            while dq and dq[0] <= now - 60:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(60 - (now - dq[0])) + 1)
            else:
                dq.append(now)
        if retry_after:
            body = json.dumps({"error": {"code": "RATE_LIMITED", "message": "Too many requests. Please slow down and try again shortly.", "details": {"retry_after_seconds": retry_after}}}).encode()
            await send({
                "type": "http.response.start", "status": 429,
                "headers": [(b"content-type", b"application/json"), (b"retry-after", str(retry_after).encode()), (b"content-length", str(len(body)).encode())],
            })
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)
