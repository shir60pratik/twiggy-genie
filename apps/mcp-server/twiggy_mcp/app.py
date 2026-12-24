"""Twiggy Genie MCP server application (official MCP Python SDK, Streamable HTTP at /mcp).

Authentication
--------------
Every request to /mcp must carry `Authorization: Bearer <twiggy access token>` (a normal user JWT
from /api/auth/login, /api/auth/register or /api/eval/token). The token is validated against the
commerce API (`GET /api/auth/me`) before the MCP session is allowed to start, and is then forwarded
on every tool call so the REST API can enforce ownership and safety for that exact user.
Optionally, if MCP_API_KEY is configured, requests must also carry `X-MCP-Key: <key>`.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from .api_client import ApiError, validate_token
from .config import settings
from .tools import register_tools

logger = logging.getLogger("twiggy.mcp")

mcp = MCPServer(
    "twiggy-genie",
    instructions=(
        "Twiggy Genie food-ordering tools. All tools act on behalf of the authenticated user identified by the "
        "bearer token. Always search with search_restaurants, add safe dishes with add_to_cart, call preview_order "
        "and wait for the user's explicit confirmation before place_order. Orders above Rs 2000 need a second "
        "explicit confirmation (acknowledge_high_value=true). Never bypass the Food Safety Shield."
    ),
)
register_tools(mcp)

_mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    streamable_http_path="/mcp",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

_ALLOWED_ORIGINS = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]


def _cors_headers(origin: str | None) -> list[tuple[bytes, bytes]]:
    if not origin:
        return []
    if origin in _ALLOWED_ORIGINS or "*" in _ALLOWED_ORIGINS:
        allow = origin
    else:
        return []
    return [
        (b"access-control-allow-origin", allow.encode("latin-1")),
        (b"access-control-allow-methods", b"GET, POST, DELETE, OPTIONS"),
        (b"access-control-allow-headers", b"Authorization, Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version, X-MCP-Key, Last-Event-ID"),
        (b"access-control-expose-headers", b"Mcp-Session-Id, MCP-Protocol-Version"),
        (b"vary", b"Origin"),
    ]


def _json_response(status: int, payload: dict[str, Any], extra_headers: list[tuple[bytes, bytes]] | None = None) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
    body = json.dumps(payload).encode("utf-8")
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    headers.extend(extra_headers or [])
    return status, headers, body


class McpAuthMiddleware:
    """Pure ASGI gate in front of the MCP Streamable HTTP app."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    async def _send(self, send: Any, status: int, headers: list[tuple[bytes, bytes]], body: bytes) -> None:
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def _validate(self, token: str) -> dict[str, Any] | None:
        key = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = time.monotonic()
        cached = self._cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
        try:
            user = await validate_token(token)
        except ApiError as exc:
            # API unreachable: do not cache, surface as 503 so clients can retry.
            raise
        if user is None:
            self._cache.pop(key, None)
            return None
        if len(self._cache) > 2000:
            self._cache = {k: v for k, v in self._cache.items() if v[0] > now}
        self._cache[key] = (now + settings.auth_cache_seconds, user)
        return user

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw_headers = scope.get("headers") or []
        headers: dict[bytes, str] = {}
        for k, v in raw_headers:
            headers[k.decode("latin-1").lower()] = v.decode("latin-1")
        origin = headers.get("origin")
        cors = _cors_headers(origin)
        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()

        if method == "OPTIONS":
            status, hdrs, body = _json_response(204, {}, cors)
            await self._send(send, status, hdrs, body)
            return

        if path == "/health":
            status, hdrs, body = _json_response(200, {"status": "ok", "service": "twiggy-genie-mcp", "transport": "streamable-http", "endpoint": "/mcp"}, cors)
            await self._send(send, status, hdrs, body)
            return

        if path == "/" and method == "GET":
            status, hdrs, body = _json_response(
                200,
                {
                    "name": "Twiggy Genie MCP server",
                    "transport": "streamable-http",
                    "endpoint": "/mcp",
                    "auth": "Authorization: Bearer <twiggy access token>",
                    "tools": ["search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"],
                },
                cors,
            )
            await self._send(send, status, hdrs, body)
            return

        if path != "/mcp" and not path.startswith("/mcp/"):
            status, hdrs, body = _json_response(404, {"error": {"code": "NOT_FOUND", "message": "Use the /mcp endpoint for MCP requests."}}, cors)
            await self._send(send, status, hdrs, body)
            return

        auth = headers.get("authorization", "")
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not token:
            status, hdrs, body = _json_response(
                401,
                {"error": {"code": "UNAUTHORIZED", "message": "Missing bearer token. Send Authorization: Bearer <twiggy access token>."}},
                cors + [(b"www-authenticate", b'Bearer realm="twiggy-genie"')],
            )
            await self._send(send, status, hdrs, body)
            return

        if settings.api_key and headers.get("x-mcp-key", "") != settings.api_key:
            status, hdrs, body = _json_response(403, {"error": {"code": "FORBIDDEN", "message": "A valid X-MCP-Key header is required for this MCP server."}}, cors)
            await self._send(send, status, hdrs, body)
            return

        try:
            user = await self._validate(token)
        except ApiError as exc:
            status, hdrs, body = _json_response(503, exc.envelope(), cors)
            await self._send(send, status, hdrs, body)
            return

        if user is None:
            status, hdrs, body = _json_response(
                401,
                {"error": {"code": "UNAUTHORIZED", "message": "Invalid or expired bearer token."}},
                cors + [(b"www-authenticate", b'Bearer realm="twiggy-genie", error="invalid_token"')],
            )
            await self._send(send, status, hdrs, body)
            return

        scope.setdefault("state", {})["mcp_user"] = {"id": user.get("id"), "email": user.get("email")}

        async def send_with_cors(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start" and cors:
                existing = {k.lower() for k, _ in message.get("headers") or []}
                merged = list(message.get("headers") or [])
                for k, v in cors:
                    if k not in existing:
                        merged.append((k, v))
                message["headers"] = merged
            await send(message)

        await self.app(scope, receive, send_with_cors)


app = McpAuthMiddleware(_mcp_app)
