"""Genie agent orchestrator: conversation lifecycle, SSE streaming, tool runtime and guards.

Every model engine (the deterministic local planner or the optional LLM agent) works through this
runtime. Tool calls travel over the authenticated MCP server using the caller's own bearer token.
Independently of the engine, the runtime enforces:

* confirmation guard — place_order is blocked unless a preview is pending, the confirmation ID
  matches the latest preview, and enough explicit confirmations were counted (2 for > Rs 2000);
  acknowledge_high_value / acknowledge_budget_override are set by the runtime, not by the model;
* budget guard — preview_order's accept_budget_override only takes effect when the user actually
  consented (affirmative reply to a budget question or an explicit override phrase);
* state machine — cart changes clear stale previews; place_order clears the preview/cart state;
  tool calls emit cart / cards / preview / order / tracking events for the live UI.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import time
from contextlib import suppress
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import SessionLocal
from ..errors import not_found
from ..models import Conversation, Message, User
from .confirm import is_affirmative, is_negative
from .llm_agent import LLMError, resolve_llm, run_llm_agent
from .local_agent import AgentContext, fmt_inr, run_local_agent
from .mcp_client import ALLOWED_TOOLS, McpClient

logger = logging.getLogger("twiggy.agent.service")

_PREVIEW_QUESTION_RE = re.compile(
    r"\b(eta|how long|when will|how much|total|summary|what'?s in|what is in|which address|deliver to|where|breakdown|items?|include[sd]?)\b",
    re.IGNORECASE,
)
_OVERRIDE_RE = re.compile(
    r"\b(above (?:my |the )?budget|over (?:my |the )?budget|exceed(?:ing)? (?:my |the )?budget|"
    r"override (?:my |the )?budget|go ahead above|still (?:want|proceed|place|order|take it))\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Engine selection / description
# ---------------------------------------------------------------------------
def choose_engine() -> tuple[str, str, dict[str, Any] | None]:
    cfg = resolve_llm()
    if cfg is not None:
        return "llm", f"{cfg['provider']}:{cfg['model']}", cfg
    return "local", "local-planner-v1", None


def describe_engine() -> dict[str, Any]:
    engine, model, cfg = choose_engine()
    return {
        "engine": engine,
        "model": model,
        "provider": cfg["provider"] if cfg else "local",
        "llm_configured": cfg is not None,
        "configured_provider": settings.LLM_PROVIDER,
        "engines": {
            "local": {
                "name": "Local deterministic planner",
                "description": "Rule-based NLU + tool-calling planner using the same eight MCP tools. Default when no LLM key is configured; exercised by tests and evaluations.",
            },
            "llm": {
                "name": "OpenAI-compatible LLM tool-calling agent",
                "description": "Same MCP tools with server-side confirmation guards. Requires LLM_PROVIDER + LLM_API_KEY (or a local Ollama endpoint).",
            },
        },
    }


# ---------------------------------------------------------------------------
# Conversation state helpers
# ---------------------------------------------------------------------------
def advance_state_for_user_message(state: dict[str, Any], message: str) -> None:
    """Update confirmation / budget-consent counters based on the user's latest message.

    Runs before the planner so `confirm_count` reflects THIS user turn when a planner decides
    whether to call place_order. Affirmations that include change words or negations are never
    counted (see agent.confirm.is_affirmative).
    """
    text = (message or "").strip()
    lower = text.lower()
    pending = state.get("pending_confirmation")
    if isinstance(pending, dict):
        if is_affirmative(text):
            state["confirm_count"] = int(state.get("confirm_count") or 0) + 1
        elif is_negative(text):
            state["pending_confirmation"] = None
            state["confirm_count"] = 0
            state["cancelled_confirmation_id"] = pending.get("confirmation_id")
        elif not _PREVIEW_QUESTION_RE.search(lower):
            # The user moved on (cart edit, new search, cancel/track, checkout ...): the old preview is stale.
            state["pending_confirmation"] = None
            state["confirm_count"] = 0

    if state.get("budget_consent_pending"):
        if is_affirmative(text) or _OVERRIDE_RE.search(lower):
            state["budget_override_consented"] = True
            state["budget_consent_pending"] = False
        elif is_negative(text):
            state["budget_override_consented"] = False
            state["budget_consent_pending"] = False


def _trim_preview(data: dict[str, Any]) -> dict[str, Any]:
    addr = data.get("delivery_address") or data.get("address") or {}
    totals = data.get("totals") or {}
    restaurant = data.get("restaurant") or {}
    total = data.get("total")
    if total is None:
        total = totals.get("total")
    return {
        "confirmation_id": data.get("confirmation_id"),
        "status": data.get("status"),
        "expires_at": data.get("expires_at"),
        "expires_in_seconds": data.get("expires_in_seconds"),
        "high_value": bool(data.get("high_value")),
        "high_value_threshold": data.get("high_value_threshold", settings.HIGH_VALUE_THRESHOLD),
        "budget": data.get("budget"),
        "restaurant": {k: restaurant.get(k) for k in ("id", "name", "city", "cuisine", "rating")},
        "address": addr,
        "delivery_address": addr,
        "items": [
            {k: i.get(k) for k in ("dish_id", "name", "quantity", "unit_price", "line_total", "veg_type", "jain_friendly", "spice_level")}
            for i in (data.get("items") or [])
        ],
        "totals": totals,
        "total": total,
        "eta_minutes": data.get("eta_minutes"),
    }


def _store_preview(state: dict[str, Any], data: dict[str, Any]) -> None:
    trimmed = _trim_preview(data)
    budget = data.get("budget") or {}
    state["preview"] = trimmed
    state["pending_confirmation"] = {
        "confirmation_id": data.get("confirmation_id"),
        "total": trimmed.get("total"),
        "high_value": bool(data.get("high_value") or data.get("requires_high_value_confirmation")),
        "budget_overridden": bool(budget.get("over_budget")),
        "budget_cap": budget.get("cap"),
        "restaurant_name": (trimmed.get("restaurant") or {}).get("name"),
        "item_count": sum(int(i.get("quantity") or 0) for i in trimmed.get("items") or []),
        "eta_minutes": data.get("eta_minutes"),
        "expires_at": data.get("expires_at"),
    }
    state["confirm_count"] = 0
    state["cancelled_confirmation_id"] = None
    state["pending_preview_budget_override"] = False
    state["budget_consent_pending"] = False
    state["budget_override_consented"] = bool(budget.get("over_budget"))


def _trim_order(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "order_id": data.get("order_id"),
        "order_number": data.get("order_number"),
        "status": data.get("status"),
        "status_label": data.get("status_label"),
        "total": (data.get("totals") or {}).get("total"),
        "restaurant": (data.get("restaurant") or {}).get("name"),
        "eta_minutes": data.get("eta_minutes"),
        "placed_at": data.get("placed_at"),
        "items": [{"name": i.get("name"), "quantity": i.get("quantity")} for i in (data.get("items") or [])],
    }


# ---------------------------------------------------------------------------
# Tool summaries (shown in the UI tool-activity panel and stored in history)
# ---------------------------------------------------------------------------
def _tool_summary(name: str, res: dict[str, Any]) -> str:
    if not res.get("ok"):
        err = res.get("error") or {}
        msg = str(err.get("message") or "failed")
        code = str(err.get("code") or "ERROR")
        if len(msg) > 110:
            msg = msg[:107].rstrip() + "…"
        return f"{code}: {msg}"
    d = res.get("data") or {}
    if name == "search_restaurants":
        n = len(d.get("results") or [])
        if n == 0:
            return f"No safe matches · {d.get('total_eligible', 0)} eligible"
        return f"{n} safe match{'es' if n != 1 else ''} · {d.get('total_restaurants_matching', 0)} restaurant(s)"
    if name == "get_menu":
        r = d.get("restaurant") or {}
        return f"{r.get('name', 'Menu')} · {d.get('safe_dish_count', len(d.get('dishes') or []))} safe dishes"
    if name == "add_to_cart":
        items = d.get("items") or []
        total = (d.get("totals") or {}).get("total")
        base = f"{d.get('action') or 'updated'} · cart: {sum(int(i.get('quantity', 0)) for i in items)} item(s)"
        return base + (f" · {fmt_inr(total)}" if total is not None else "")
    if name == "view_cart":
        if d.get("empty") or not d.get("items"):
            return "Cart is empty"
        total = (d.get("totals") or {}).get("total")
        return f"{sum(int(i.get('quantity', 0)) for i in (d.get('items') or []))} item(s) · {fmt_inr(total)}"
    if name == "preview_order":
        total = d.get("total")
        if total is None:
            total = (d.get("totals") or {}).get("total")
        out = f"Preview ready · {fmt_inr(total)} · ETA {d.get('eta_minutes')} min"
        if d.get("high_value"):
            out += " · high-value double confirmation"
        budget = d.get("budget") or {}
        if budget.get("over_budget"):
            out += f" · over budget by {fmt_inr(budget.get('over_by'))}"
        return out
    if name == "place_order":
        return f"Order {d.get('order_number')} placed · {fmt_inr((d.get('totals') or {}).get('total'))}"
    if name == "track_order":
        return f"{d.get('order_number')} · {d.get('status_label') or d.get('status')}"
    if name == "cancel_order":
        return f"Order {d.get('order_number')} cancelled"
    return "ok"


def _public_args(args: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in (args or {}).items():
        if v is None or v == [] or v == "" or v is False:
            continue
        if isinstance(v, str) and len(v) > 120:
            v = v[:117] + "…"
        out[k] = v
    return out


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'), default=str)}\n\n"


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------
def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _user_dict(user: User) -> dict[str, Any]:
    p = user.profile
    return {
        "id": user.id,
        "name": user.name,
        "city": p.city,
        "diet": p.diet,
        "allergens": list(p.allergens or []),
        "budget": float(p.budget) if p.budget is not None else None,
        "spice_preference": p.spice_preference,
        "favourite_cuisines": list(p.favourite_cuisines or []),
    }


def _title_from_message(message: str) -> str:
    t = " ".join((message or "").split())
    if len(t) > 60:
        t = t[:57].rstrip() + "…"
    return t or "New conversation"


def get_owned_conversation(db: Session, user: User, conversation_id: str) -> Conversation:
    conv = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if conv is None:
        raise not_found("CONVERSATION_NOT_FOUND", "Conversation not found")
    return conv


def start_chat_turn(db: Session, user: User, conversation_id: str | None, message: str) -> dict[str, Any]:
    """Resolve/create the conversation, advance the state machine and persist the user message."""
    conv: Conversation | None = None
    if conversation_id:
        conv = get_owned_conversation(db, user, conversation_id)
    if conv is None:
        conv = Conversation(user_id=user.id, title=_title_from_message(message), state={})
        db.add(conv)
        db.flush()

    previous = db.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.asc(), Message.id.asc())
    ).all()
    history = [{"role": m.role, "content": m.content} for m in previous][-16:]

    state = copy.deepcopy(conv.state or {})
    advance_state_for_user_message(state, message)

    db.add(Message(conversation_id=conv.id, role="user", content=message, tool_trace=[], cards=[]))
    conv.updated_at = utcnow()
    db.commit()
    return {
        "conversation_id": conv.id,
        "state": state,
        "history": history,
        "user": _user_dict(user),
    }


def save_assistant_turn(conversation_id: str, state: dict[str, Any], content: str, tool_trace: list[dict[str, Any]], cards: list[dict[str, Any]]) -> None:
    with SessionLocal() as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            return
        conv.state = state or {}
        conv.updated_at = utcnow()
        db.add(
            Message(
                conversation_id=conversation_id,
                role="assistant",
                content=content or "",
                tool_trace=tool_trace or [],
                cards=cards or [],
            )
        )
        db.commit()


# ---------------------------------------------------------------------------
# Streaming chat
# ---------------------------------------------------------------------------
def stream_chat(
    *,
    conversation_id: str,
    user_dict: dict[str, Any],
    token: str,
    message: str,
    state: dict[str, Any],
    history: list[dict[str, str]],
) -> AsyncIterator[str]:
    """Return an async generator of SSE strings for one chat turn."""

    async def generator() -> AsyncIterator[str]:
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        collected: list[str] = []

        def emit(event: str, data: dict[str, Any]) -> None:
            queue.put_nowait((event, data))

        def emit_token(chunk: str) -> None:
            if not chunk:
                return
            collected.append(chunk)
            emit("token", {"text": chunk})

        async def produce() -> None:
            engine, model, llm_cfg = choose_engine()
            trace: list[dict[str, Any]] = []
            last_cards: list[dict[str, Any]] = []
            final_text = ""
            persisted = False

            def persist() -> None:
                nonlocal persisted
                if persisted:
                    return
                persisted = True
                try:
                    save_assistant_turn(conversation_id, state, final_text, trace, last_cards[-6:])
                except Exception:  # noqa: BLE001
                    logger.exception("failed to persist assistant turn")

            def finish_turn() -> None:
                # Persist state BEFORE the terminal `done` event: once the client sees `done` it may close
                # the stream, and the producer task can be cancelled while awaiting cleanup.
                persist()
                emit(
                    "done",
                    {
                        "conversation_id": conversation_id,
                        "engine": engine,
                        "model": model,
                        "message": final_text,
                        "tool_trace": trace[-20:],
                    },
                )

            emit("meta", {"conversation_id": conversation_id, "engine": engine, "model": model})
            try:
                mcp = await McpClient.connect(token)
            except Exception as exc:  # noqa: BLE001
                logger.warning("MCP connection failed: %s", exc)
                err = {
                    "code": "MCP_UNAVAILABLE",
                    "message": "I can't reach the ordering service right now, so I couldn't check safety or your cart. Nothing was changed — please try again in a moment.",
                }
                emit_token(err["message"])
                final_text = err["message"]
                emit("error", err)
                finish_turn()
                return

            try:
                tool_schemas = await mcp.list_tools() if engine == "llm" else []

                async def call_tool(name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
                    args = dict(raw_args or {})
                    call_id = f"t{len(trace) + 1}"
                    display_args = _public_args(args)
                    emit("tool_start", {"id": call_id, "tool": name, "args": display_args})
                    started = time.perf_counter()

                    def finish(res: dict[str, Any], *, blocked: bool = False) -> dict[str, Any]:
                        ms = int(round((time.perf_counter() - started) * 1000))
                        ok = bool(res.get("ok"))
                        if name == "preview_order":
                            if ok:
                                d = res["data"]
                                _store_preview(state, d)
                                emit("preview", d)
                            else:
                                state["pending_confirmation"] = None
                                state["confirm_count"] = 0
                                state["preview"] = None
                                err = res.get("error") or {}
                                if err.get("code") == "BUDGET_EXCEEDED":
                                    state["budget_consent_pending"] = True
                                    state["budget_override_consented"] = False
                        elif name == "place_order":
                            if ok:
                                d = res["data"]
                                state["pending_confirmation"] = None
                                state["preview"] = None
                                state["confirm_count"] = 0
                                state["cancelled_confirmation_id"] = None
                                state["pending_quantity"] = None
                                state["pending_clarification"] = None
                                state["pending_preview_budget_override"] = False
                                state["budget_consent_pending"] = False
                                state["budget_override_consented"] = False
                                state["last_order_id"] = d.get("order_id")
                                state["last_order"] = _trim_order(d)
                                emit("order", d)
                            else:
                                err = res.get("error") or {}
                                if err.get("code") in (
                                    "CONFIRMATION_EXPIRED",
                                    "CONFIRMATION_CART_CHANGED",
                                    "CONFIRMATION_SUPERSEDED",
                                    "CONFIRMATION_ALREADY_USED",
                                    "CONFIRMATION_NOT_FOUND",
                                ):
                                    state["pending_confirmation"] = None
                                    state["confirm_count"] = 0
                        elif name == "add_to_cart":
                            if ok:
                                d = res["data"]
                                emit("cart", d)
                                if state.get("pending_confirmation"):
                                    state["pending_confirmation"] = None
                                    state["preview"] = None
                                    state["confirm_count"] = 0
                                state["budget_override_consented"] = False
                            else:
                                err = res.get("error") or {}
                                if err.get("code") == "BUDGET_EXCEEDED":
                                    state["budget_consent_pending"] = True
                                    state["budget_override_consented"] = False
                        elif name == "view_cart":
                            if ok:
                                emit("cart", res["data"])
                        elif name == "search_restaurants":
                            if ok:
                                results = res["data"].get("results") or []
                                if results:
                                    top_cards = results[:4]
                                    emit(
                                        "cards",
                                        {
                                            "items": top_cards,
                                            "total_eligible": res["data"].get("total_eligible"),
                                            "query": args.get("q"),
                                        },
                                    )
                                    last_cards[:] = top_cards
                        elif name == "track_order":
                            if ok:
                                emit("tracking", {"order": res["data"]})
                        elif name == "cancel_order":
                            if ok:
                                state["last_order"] = _trim_order(res["data"])
                                emit("order", res["data"])

                        summary = _tool_summary(name, res)
                        entry: dict[str, Any] = {
                            "id": call_id,
                            "tool": name,
                            "args": display_args,
                            "ok": ok,
                            "ms": ms,
                            "summary": summary,
                        }
                        if not ok:
                            err = res.get("error") or {}
                            entry["error"] = {"code": err.get("code"), "message": err.get("message")}
                        if blocked:
                            entry["blocked_by_guard"] = True
                        trace.append(entry)
                        end_payload: dict[str, Any] = {"id": call_id, "tool": name, "ok": ok, "ms": ms, "summary": summary}
                        if entry.get("error"):
                            end_payload["error"] = entry["error"]
                        emit("tool_end", end_payload)
                        return res

                    # --- server-side orchestrator guards (independent of the engine) ---
                    if name == "preview_order":
                        if args.get("accept_budget_override") and not state.get("budget_override_consented"):
                            args["accept_budget_override"] = False
                    elif name == "place_order":
                        pending = state.get("pending_confirmation") or {}
                        required = 2 if pending.get("high_value") else 1
                        count = int(state.get("confirm_count") or 0)
                        cid = args.get("confirmation_id")
                        block_msg: str | None = None
                        if not pending.get("confirmation_id"):
                            block_msg = (
                                "No preview is waiting for confirmation. Call preview_order, show the preview to the user "
                                "and wait for their explicit yes before placing an order."
                            )
                        elif not cid:
                            block_msg = "place_order requires the confirmation_id returned by the latest preview_order call."
                        elif cid != pending.get("confirmation_id"):
                            block_msg = "That confirmation_id is not from the latest preview. Use the confirmation_id returned by the most recent preview_order call."
                        elif count < required:
                            if required == 2 and count == 1:
                                block_msg = (
                                    f"This order totals {fmt_inr(pending.get('total'))}, above {fmt_inr(settings.HIGH_VALUE_THRESHOLD)}. "
                                    "Ask the user to confirm this total a second time; only after their second explicit yes call "
                                    "place_order again with acknowledge_high_value=true."
                                )
                            else:
                                block_msg = (
                                    "The user has not explicitly confirmed the order preview yet. Ask them to confirm and wait for "
                                    "their reply before calling place_order."
                                )
                        if block_msg is not None:
                            blocked_res = {"ok": False, "error": {"code": "CONFIRMATION_REQUIRED", "message": block_msg, "details": {}}}
                            return finish(blocked_res, blocked=True)
                        # The runtime, not the model, decides the acknowledgement flags.
                        args["confirmation_id"] = pending["confirmation_id"]
                        args["acknowledge_high_value"] = bool(pending.get("high_value"))
                        args["acknowledge_budget_override"] = bool(pending.get("budget_overridden"))

                    try:
                        res = await mcp.call_tool(name, args)
                    except Exception as exc:  # noqa: BLE001 - McpClient already catches; defensive
                        logger.warning("tool %s failed: %s", name, exc)
                        res = {"ok": False, "error": {"code": "MCP_UNAVAILABLE", "message": "The ordering service is temporarily unavailable. Nothing was changed.", "details": {}}}
                    return finish(res)

                ctx = AgentContext(
                    user=user_dict,
                    user_message=message,
                    history=history,
                    state=state,
                    call_tool=call_tool,
                    emit_token=emit_token,
                    emit=emit,
                    engine=engine,
                    model=model,
                    extra={"tool_schemas": tool_schemas, "llm": llm_cfg},
                )

                try:
                    if engine == "llm":
                        try:
                            result_text = await run_llm_agent(ctx, llm_cfg or {}, tool_schemas)
                        except LLMError as exc:
                            logger.warning("LLM engine failed (%s); falling back to the local planner", exc)
                            if not collected and not trace:
                                result_text = await run_local_agent(ctx)
                            else:
                                msg = "I hit a snag while thinking that through, so I stopped. Nothing was ordered. Could you try rephrasing or asking again?"
                                emit_token(msg)
                                result_text = msg
                    else:
                        result_text = await run_local_agent(ctx)
                    final_text = "".join(collected).strip() or result_text or ""
                except Exception as exc:  # noqa: BLE001
                    logger.exception("agent turn failed: %s", exc)
                    err = {"code": "AGENT_ERROR", "message": "Something went wrong while I was working on that. Please try again."}
                    emit("error", err)
                    final_text = "".join(collected).strip() or err["message"]
                finish_turn()
            finally:
                persist()
                with suppress(BaseException):
                    await mcp.close()

        task = asyncio.create_task(produce())

        async def runner() -> None:
            try:
                await task
            except Exception:  # noqa: BLE001
                logger.exception("chat producer crashed")
                queue.put_nowait(("error", {"code": "AGENT_ERROR", "message": "Something went wrong while I was working on that. Please try again."}))
            finally:
                queue.put_nowait(None)

        runner_task = asyncio.create_task(runner())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event, data = item
                yield _sse(event, data)
        finally:
            if not task.done():
                task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
            if not runner_task.done():
                runner_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await runner_task

    return generator()
