"""MCP client used by the Genie agent.

Connects to the Twiggy Genie MCP server over Streamable HTTP (official MCP Python SDK client) using
the end user's own bearer token. Every tool call the agent makes therefore travels through the
authenticated MCP endpoint and the same commerce backend as the REST API and the public /mcp endpoint.
"""
from __future__ import annotations

import json
import logging
from contextlib import AsyncExitStack
from typing import Any

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from ..config import settings

logger = logging.getLogger("twiggy.agent.mcp")

ALLOWED_TOOLS: tuple[str, ...] = (
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
)


class McpConnectionError(Exception):
    pass


def parse_call_result(result: Any) -> dict[str, Any]:
    """Convert an MCP CallToolResult into {'ok': True, 'data': ...} or {'ok': False, 'error': {...}}."""
    text_parts: list[str] = []
    for item in getattr(result, "content", None) or []:
        if getattr(item, "type", None) == "text":
            text_parts.append(getattr(item, "text", "") or "")
    text = "".join(text_parts).strip()

    data: Any = None
    if text:
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            data = None
    if data is None and getattr(result, "structured_content", None) is not None:
        data = result.structured_content

    is_error = bool(getattr(result, "is_error", False))
    if is_error:
        err = None
        if isinstance(data, dict):
            err = data.get("error") if isinstance(data.get("error"), dict) else None
            if err is None and ("code" in data or "message" in data):
                err = data
        if not isinstance(err, dict):
            err = {"code": "TOOL_ERROR", "message": text or "The tool call failed.", "details": {}}
        return {"ok": False, "error": {"code": str(err.get("code") or "TOOL_ERROR"), "message": str(err.get("message") or "The tool call failed."), "details": err.get("details") or {}}}
    if isinstance(data, dict):
        return {"ok": True, "data": data}
    return {"ok": True, "data": {"text": text}}


class McpClient:
    """One MCP ClientSession bound to one user's bearer token."""

    def __init__(self, session: ClientSession, stack: AsyncExitStack) -> None:
        self._session = session
        self._stack = stack
        self._tools: list[dict[str, Any]] | None = None

    @classmethod
    async def connect(cls, token: str) -> "McpClient":
        stack = AsyncExitStack()
        try:
            http_client = await stack.enter_async_context(
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=settings.MCP_TIMEOUT_SECONDS)
            )
            streams = await stack.enter_async_context(streamable_http_client(settings.MCP_SERVER_URL, http_client=http_client))
            read_stream, write_stream = streams[0], streams[1]
            session = await stack.enter_async_context(ClientSession(read_stream, write_stream))
            await session.initialize()
            return cls(session, stack)
        except Exception as exc:  # noqa: BLE001 - surface a single connection error type
            await stack.aclose()
            raise McpConnectionError(f"Could not connect to the MCP server at {settings.MCP_SERVER_URL}: {exc}") from exc

    async def list_tools(self) -> list[dict[str, Any]]:
        if self._tools is None:
            res = await self._session.list_tools()
            tools: list[dict[str, Any]] = []
            for t in res.tools:
                schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}
                schema = dict(schema)
                schema.setdefault("type", "object")
                schema.setdefault("properties", {})
                tools.append({"name": t.name, "description": t.description or "", "input_schema": schema})
            self._tools = tools
        return self._tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in ALLOWED_TOOLS:
            return {"ok": False, "error": {"code": "UNKNOWN_TOOL", "message": f'Tool "{name}" is not available.', "details": {}}}
        try:
            result = await self._session.call_tool(name, arguments or {})
        except Exception as exc:  # noqa: BLE001
            logger.warning("MCP tool call %s failed at transport level: %s", name, exc)
            return {"ok": False, "error": {"code": "MCP_UNAVAILABLE", "message": "The ordering service is temporarily unavailable. Nothing was changed.", "details": {"reason": str(exc)[:200]}}}
        return parse_call_result(result)

    async def close(self) -> None:
        try:
            await self._stack.aclose()
        except Exception as exc:  # noqa: BLE001 - best-effort close
            logger.debug("MCP session close warning: %s", exc)
