"""Order preview, placement, tracking, cancellation and SSE status updates."""
from __future__ import annotations

import asyncio
import json
import time
from typing import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..models import Order, Restaurant, User
from ..schemas import CancelOrderRequest, PlaceOrderRequest, PreviewRequest
from ..security import client_ip, get_current_user
from ..services import orders as order_service
from ..services.confirmations import place_order, preview_order

router = APIRouter(prefix="/orders", tags=["orders"])

TERMINAL = {"DELIVERED", "CANCELLED"}


@router.post("/preview")
def preview(payload: PreviewRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return preview_order(
        db, user, address_id=payload.address_id, delivery_instructions=payload.delivery_instructions,
        accept_budget_override=payload.accept_budget_override, ip=client_ip(request),
    )


@router.post("", status_code=201)
def place(payload: PlaceOrderRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return place_order(
        db, user, payload.confirmation_id, acknowledge_high_value=payload.acknowledge_high_value,
        acknowledge_budget_override=payload.acknowledge_budget_override, ip=client_ip(request),
    )


@router.get("")
def list_my_orders(limit: int = 30, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"orders": order_service.list_orders(db, user, limit=limit)}


@router.get("/{order_ref}/events")
async def order_events(order_ref: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Server-Sent Events stream: emits the full order whenever its status/timeline changes."""
    initial = order_service.get_order_public(db, user, order_ref)
    order_id = initial["order_id"]

    async def event_stream() -> AsyncIterator[str]:
        last_signature: str | None = None
        last_sent = 0.0
        started = time.monotonic()
        while True:
            if await request.is_disconnected():
                break
            with SessionLocal() as poll_db:
                order = poll_db.get(Order, order_id)
                if order is None or order.user_id != user.id:
                    break
                payload = order_service.serialize_order(order, poll_db.get(Restaurant, order.restaurant_id))
            signature = json.dumps({"status": payload["status"], "timeline": len(payload["timeline"])}, sort_keys=True)
            now = time.monotonic()
            if signature != last_signature:
                yield f"event: order\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"
                last_signature = signature
                last_sent = now
                if payload["status"] in TERMINAL:
                    break
            elif now - last_sent >= 15:
                yield ": keep-alive\n\n"
                last_sent = now
            if now - started > 1800:  # safety bound for a single SSE connection
                break
            await asyncio.sleep(1.0)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.get("/{order_ref}")
def get_order(order_ref: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order_service.get_order_public(db, user, order_ref)


@router.post("/{order_ref}/cancel")
def cancel(order_ref: str, payload: CancelOrderRequest | None = None, request: Request = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return order_service.cancel_order(db, user, order_ref, reason=payload.reason if payload else None, ip=client_ip(request))
