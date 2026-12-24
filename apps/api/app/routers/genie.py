"""Genie agent endpoints: streaming chat (SSE), conversations, suggestions and engine status."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent import service as genie_service
from ..agent.mcp_client import ALLOWED_TOOLS
from ..config import settings
from ..database import get_db
from ..errors import not_found, unauthorized, unprocessable
from ..models import Conversation, Message, User
from ..schemas import ChatRequest, ConversationCreateRequest
from ..security import bearer_scheme, client_ip, get_current_user

router = APIRouter(prefix="/genie", tags=["genie"])

# Re-exported so main.py can call `genie.describe_engine()`.
describe_engine = genie_service.describe_engine


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _conv_summary(conv: Conversation, last_message: str | None = None) -> dict[str, Any]:
    return {
        "id": conv.id,
        "title": conv.title,
        "created_at": _iso(conv.created_at),
        "updated_at": _iso(conv.updated_at),
        "last_message": last_message,
    }


@router.post("/chat")
async def genie_chat(
    payload: ChatRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream one chat turn as Server-Sent Events.

    Events: meta, token, tool_start, tool_end, cards, cart, preview, order, tracking, error, done.
    """
    if credentials is None or not credentials.credentials:
        raise unauthorized("A valid bearer token is required")
    message = payload.message.strip()
    if not message:
        raise unprocessable("EMPTY_MESSAGE", "Message cannot be empty")
    turn = genie_service.start_chat_turn(db, user, payload.conversation_id, message)
    stream = genie_service.stream_chat(
        conversation_id=turn["conversation_id"],
        user_dict=turn["user"],
        token=credentials.credentials,
        message=message,
        state=turn["state"],
        history=turn["history"],
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/conversations")
def list_conversations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    convs = db.scalars(
        select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()).limit(60)
    ).all()
    out = []
    for c in convs:
        last = db.scalar(
            select(Message).where(Message.conversation_id == c.id).order_by(Message.created_at.desc(), Message.id.desc()).limit(1)
        )
        snippet = (last.content or "").strip().replace("\n", " ")[:120] if last else ""
        out.append(_conv_summary(c, snippet))
    return {"conversations": out}


@router.post("/conversations", status_code=201)
def create_conversation(
    payload: ConversationCreateRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    title = (payload.title.strip()[:160] if payload and payload.title else "") or "New conversation"
    conv = Conversation(user_id=user.id, title=title, state={})
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return {"conversation": _conv_summary(conv)}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = genie_service.get_owned_conversation(db, user, conversation_id)
    msgs = db.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.asc(), Message.id.asc())
    ).all()
    state = conv.state or {}
    return {
        "conversation": _conv_summary(conv),
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "tool_trace": m.tool_trace or [],
                "cards": m.cards or [],
                "created_at": _iso(m.created_at),
            }
            for m in msgs
        ],
        "preview": state.get("preview"),
        "last_order": state.get("last_order"),
        "pending_confirmation": bool(state.get("pending_confirmation")),
        "pending_cart_replacement": bool(state.get("pending_cart_replacement")),
    }


@router.patch("/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: str,
    payload: ConversationCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = genie_service.get_owned_conversation(db, user, conversation_id)
    title = (payload.title or "").strip()[:160]
    if not title:
        raise unprocessable("INVALID_TITLE", "Title cannot be empty")
    conv.title = title
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"conversation": _conv_summary(conv)}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = genie_service.get_owned_conversation(db, user, conversation_id)
    db.delete(conv)
    db.commit()
    return {"ok": True, "deleted_id": conversation_id}


@router.get("/suggestions")
def suggestions(user: User = Depends(get_current_user)):
    p = user.profile
    name = (user.name or "").split(" ")[0] or "there"
    items = [
        {"label": "Spicy under ₹300", "text": "Something spicy for dinner under ₹300, no peanuts", "icon": "flame"},
        {"label": "Light Jain lunch", "text": "Light Jain lunch that arrives within 30 minutes", "icon": "leaf"},
        {"label": "Paneer butter masala for two", "text": "Order paneer butter masala for two", "icon": "utensils"},
        {"label": "Chinese without soy", "text": "Chinese dinner without soy", "icon": "soup"},
        {"label": "Dessert under ₹150", "text": "A dessert under ₹150, no tree nuts", "icon": "ice-cream"},
        {"label": "Order from Spice House", "text": "Order from Spice House, whatever they recommend", "icon": "store"},
    ]
    return {
        "greeting": f"Hi {name}! What are you craving today?",
        "city": p.city,
        "diet": p.diet,
        "suggestions": items,
    }


@router.get("/status")
def genie_status(user: User = Depends(get_current_user)):
    return {
        "ok": True,
        **describe_engine(),
        "tools": list(ALLOWED_TOOLS),
        "mcp_server_url": settings.MCP_SERVER_URL,
    }


@router.get("/engine")
def genie_engine():
    return describe_engine()
