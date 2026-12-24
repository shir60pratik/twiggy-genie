"""Shared test helpers: SSE chat client, order-event collector and official MCP client wrapper."""
from __future__ import annotations

import json
import time
from contextlib import AsyncExitStack
from typing import Any

import httpx


# ---------------------------------------------------------------------------
# REST helpers
# ---------------------------------------------------------------------------
def api_get(client: httpx.Client, token: str, path: str, **params: Any) -> httpx.Response:
    return client.get(path, params=params or None, headers={"Authorization": f"Bearer {token}"})


def api_post(client: httpx.Client, token: str, path: str, payload: dict[str, Any] | None = None) -> httpx.Response:
    return client.post(path, json=payload or {}, headers={"Authorization": f"Bearer {token}"})


def err_code(resp: httpx.Response) -> str:
    try:
        return resp.json()["error"]["code"]
    except Exception:  # noqa: BLE001
        return f"<no-envelope:{resp.status_code}>"


def add_to_cart(client: httpx.Client, token: str, dish_id: str, quantity: int = 1, **extra: Any) -> httpx.Response:
    payload = {"dish_id": dish_id, "quantity": quantity, **extra}
    return api_post(client, token, "/api/cart/items", payload)


def preview(client: httpx.Client, token: str, **extra: Any) -> httpx.Response:
    return api_post(client, token, "/api/orders/preview", extra)


def place(client: httpx.Client, token: str, confirmation_id: str, **extra: Any) -> httpx.Response:
    return api_post(client, token, "/api/orders", {"confirmation_id": confirmation_id, **extra})


def quick_order(client: httpx.Client, token: str, dish_id: str, quantity: int = 1, **extra: Any) -> dict[str, Any]:
    """Add one dish, preview, place (with ack flags from extra) and return the order payload."""
    r = add_to_cart(client, token, dish_id, quantity)
    assert r.status_code == 200, r.text[:400]
    p = preview(client, token)
    assert p.status_code == 200, p.text[:400]
    prev = p.json()
    ack = {"acknowledge_budget_override": prev["budget"]["over_budget"], "acknowledge_high_value": prev["high_value"], **extra}
    o = place(client, token, prev["confirmation_id"], **ack)
    assert o.status_code == 201, o.text[:400]
    return o.json()


def cancel_order(client: httpx.Client, token: str, order_ref: str, reason: str | None = None) -> httpx.Response:
    payload = {"reason": reason} if reason else {}
    return api_post(client, token, f"/api/orders/{order_ref}/cancel", payload)


def find_dish(client: httpx.Client, token: str, q: str, **params: Any) -> dict[str, Any] | None:
    r = api_get(client, token, "/api/dishes/search", q=q, limit=5, **params)
    if r.status_code != 200:
        return None
    results = r.json().get("results") or []
    return results[0] if results else None


# ---------------------------------------------------------------------------
# SSE parsing
# ---------------------------------------------------------------------------
def _iter_sse(response: httpx.Response):
    event_name = "message"
    data_lines: list[str] = []
    for line in response.iter_lines():
        if line == "":
            if data_lines:
                raw = "\n".join(data_lines)
                try:
                    data = json.loads(raw)
                except ValueError:
                    data = {"raw": raw}
                yield event_name, data
            event_name = "message"
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_name = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].strip())


def parse_chat_response(events: list[tuple[str, dict[str, Any]]], conversation_id: str | None = None) -> dict[str, Any]:
    by: dict[str, list[dict[str, Any]]] = {}
    for name, data in events:
        by.setdefault(name, []).append(data)
    text = "".join(t.get("text", "") for t in by.get("token", []))
    done = (by.get("done") or [{}])[-1]
    conv = (by.get("meta") or [{}])[-1].get("conversation_id") or conversation_id
    tool_calls = [{"tool": s.get("tool"), "args": s.get("args")} for s in by.get("tool_start", [])]
    return {
        "events": events,
        "by": by,
        "event_names": [n for n, _ in events],
        "text": text,
        "conversation_id": conv,
        "done": done,
        "tool_calls": tool_calls,
        "tool_trace": done.get("tool_trace") or [],
        "order": (by.get("order") or [None])[-1],
        "preview": (by.get("preview") or [None])[-1],
        "cards": (by.get("cards") or [None])[-1],
        "cart": (by.get("cart") or [None])[-1],
        "tracking": (by.get("tracking") or [None])[-1],
        "errors": by.get("error", []),
    }


def chat(api_url: str, token: str, message: str, conversation_id: str | None = None, timeout: float = 75.0) -> dict[str, Any]:
    """POST one chat turn to /api/genie/chat and collect every SSE event until `done`."""
    payload: dict[str, Any] = {"message": message}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    events: list[tuple[str, dict[str, Any]]] = []
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=10.0)) as client:
        with client.stream(
            "POST",
            f"{api_url}/api/genie/chat",
            json=payload,
            headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"},
        ) as resp:
            assert resp.status_code == 200, f"chat HTTP {resp.status_code}: {resp.read().decode('utf-8', 'replace')[:400]}"
            for name, data in _iter_sse(resp):
                events.append((name, data))
                if name == "done":
                    break
    return parse_chat_response(events, conversation_id)


def collect_order_events(api_url: str, token: str, order_ref: str, max_seconds: float = 20.0) -> list[dict[str, Any]]:
    """Stream GET /api/orders/{ref}/events and return the order snapshots until the stream ends."""
    snapshots: list[dict[str, Any]] = []
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=httpx.Timeout(max_seconds + 5.0, connect=10.0)) as client:
            with client.stream(
                "GET",
                f"{api_url}/api/orders/{order_ref}/events",
                headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"},
            ) as resp:
                assert resp.status_code == 200, f"order events HTTP {resp.status_code}"
                for name, data in _iter_sse(resp):
                    if name == "order":
                        snapshots.append(data)
                        if data.get("status") in ("DELIVERED", "CANCELLED"):
                            break
                    if time.perf_counter() - started > max_seconds:
                        break
    except httpx.TimeoutException:
        pass
    return snapshots


# ---------------------------------------------------------------------------
# Official MCP client (Streamable HTTP)
# ---------------------------------------------------------------------------
class SdkMcpClient:
    """Thin wrapper around the official MCP SDK client bound to one bearer token."""

    def __init__(self, session: Any, stack: AsyncExitStack) -> None:
        self._session = session
        self._stack = stack

    @classmethod
    async def connect(cls, mcp_url: str, token: str) -> "SdkMcpClient":
        import httpx2
        from mcp.client.session import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        stack = AsyncExitStack()
        http_client = await stack.enter_async_context(
            httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30.0)
        )
        streams = await stack.enter_async_context(streamable_http_client(mcp_url, http_client=http_client))
        session = await stack.enter_async_context(ClientSession(streams[0], streams[1]))
        await session.initialize()
        return cls(session, stack)

    async def list_tools(self) -> list[dict[str, Any]]:
        res = await self._session.list_tools()
        out = []
        for t in res.tools:
            schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {}
            out.append({"name": t.name, "description": t.description or "", "input_schema": schema})
        return out

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return the raw CallToolResult plus a parsed envelope: ok/data/error/is_error."""
        result = await self._session.call_tool(name, arguments or {})
        text = "".join(getattr(item, "text", "") or "" for item in (getattr(result, "content", None) or []) if getattr(item, "type", None) == "text")
        try:
            parsed = json.loads(text) if text else None
        except ValueError:
            parsed = None
        if parsed is None and getattr(result, "structured_content", None) is not None:
            parsed = result.structured_content
        is_error = bool(getattr(result, "is_error", False))
        if is_error:
            err = parsed.get("error", parsed) if isinstance(parsed, dict) else {"code": "TOOL_ERROR", "message": text}
            return {"ok": False, "is_error": True, "error": err, "raw_text": text}
        return {"ok": True, "is_error": False, "data": parsed if isinstance(parsed, dict) else {}, "raw_text": text}

    async def close(self) -> None:
        try:
            await self._stack.aclose()
        except BaseException:  # noqa: BLE001 - best-effort close; never mask a test assertion
            pass
