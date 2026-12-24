"""Thin async HTTP client that forwards MCP tool calls to the Twiggy commerce REST API.

Every call carries the end user's own bearer token, so the REST API (the single source of truth for
auth, cart ownership, Food Safety Shield, pricing and confirmations) enforces all rules. The MCP
server never touches the database and never makes safety or pricing decisions itself.
"""
from __future__ import annotations

from typing import Any

import httpx

from .config import settings


class ApiError(Exception):
    """Structured error returned by the commerce API (or a transport failure)."""

    def __init__(self, status_code: int, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}

    def envelope(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(base_url=settings.api_url.rstrip("/"), timeout=settings.timeout_seconds)
    return _client


async def close_client() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


def _clean(params: dict[str, Any] | None) -> dict[str, Any] | None:
    if not params:
        return None
    out: dict[str, Any] = {}
    for k, v in params.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            if not v:
                continue
            out[k] = list(v)
        else:
            out[k] = v
    return out or None


async def api_request(
    method: str,
    path: str,
    *,
    token: str,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Call the REST API with the user's bearer token. Raises ApiError on any non-2xx response."""
    if not token:
        raise ApiError(401, "UNAUTHORIZED", "A Twiggy bearer token is required.")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    try:
        resp = await _get_client().request(method, path, headers=headers, params=_clean(params), json=json_body)
    except httpx.TimeoutException as exc:
        raise ApiError(504, "API_TIMEOUT", "The Twiggy commerce API timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        raise ApiError(503, "API_UNAVAILABLE", "The Twiggy commerce API is unreachable right now. Please try again shortly.") from exc

    try:
        payload = resp.json()
    except ValueError:
        payload = None

    if resp.status_code >= 400:
        err = (payload or {}).get("error") if isinstance(payload, dict) else None
        if isinstance(err, dict):
            raise ApiError(resp.status_code, str(err.get("code") or "API_ERROR"), str(err.get("message") or "Request failed"), err.get("details") or {})
        raise ApiError(resp.status_code, "API_ERROR", f"Request failed with status {resp.status_code}.")
    if not isinstance(payload, dict):
        raise ApiError(502, "API_BAD_RESPONSE", "The Twiggy commerce API returned an unexpected response.")
    return payload


async def validate_token(token: str) -> dict[str, Any] | None:
    """Return the user profile for a bearer token, or None when the token is invalid/expired."""
    try:
        return await api_request("GET", "/api/auth/me", token=token)
    except ApiError as exc:
        if exc.status_code in (401, 403):
            return None
        raise
