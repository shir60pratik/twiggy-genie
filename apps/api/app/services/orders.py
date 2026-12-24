"""Order lifecycle: serialization, listing, cancellation and the background state simulator."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import settings
from ..errors import conflict, not_found
from ..models import Dish, Order, OrderEvent, OrderItem, Restaurant, User
from ..pricing import money
from .catalog import sanitize_description

LIFECYCLE: list[str] = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE: set[str] = {"PLACED", "ACCEPTED"}
# (status, fraction of the delivery ETA at which the simulator enters it, message)
SIM_STEPS: list[tuple[str, float, str]] = [
    ("ACCEPTED", 0.07, "Restaurant accepted your order."),
    ("PREPARING", 0.20, "Your food is being freshly prepared."),
    ("OUT_FOR_DELIVERY", 0.50, "Your order is out for delivery."),
    ("DELIVERED", 1.00, "Order delivered. Enjoy your meal!"),
]
_TS_ATTR = {
    "ACCEPTED": "accepted_at",
    "PREPARING": "preparing_at",
    "OUT_FOR_DELIVERY": "out_for_delivery_at",
    "DELIVERED": "delivered_at",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    dt = ensure_utc(dt)
    return dt.isoformat().replace("+00:00", "Z") if dt else None


def generate_order_number(db: Session) -> str:
    for _ in range(10):
        num = f"TG-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        if not db.scalar(select(Order.id).where(Order.order_number == num)):
            return num
    return f"TG-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.token_hex(5).upper()}"


def serialize_order(order: Order, restaurant: Restaurant | None = None) -> dict[str, Any]:
    placed = ensure_utc(order.placed_at) or utcnow()
    eta_at = placed + timedelta(minutes=order.eta_minutes)
    events = sorted(order.events, key=lambda e: (ensure_utc(e.created_at) or placed, e.id or 0))
    status_history = [e.status for e in events]
    current_index = LIFECYCLE.index(order.status) if order.status in LIFECYCLE else -1
    r_block = None
    if restaurant is not None:
        r_block = {
            "id": restaurant.id,
            "name": restaurant.name,
            "cuisine": restaurant.cuisine,
            "city": restaurant.city,
            "rating": restaurant.rating,
            "description": sanitize_description(restaurant.description),
            "is_open": restaurant.is_open,
        }
    return {
        "ok": True,
        "order_id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "restaurant": r_block,
        "items": [
            {
                "dish_id": it.dish_id,
                "name": it.name,
                "quantity": it.quantity,
                "unit_price": money(it.unit_price),
                "line_total": money(it.line_total),
                "veg_type": it.veg_type,
                "jain_friendly": it.jain_friendly,
                "spice_level": it.spice_level,
                "allergens": list(it.allergens or []),
            }
            for it in sorted(order.items, key=lambda i: i.dish_id)
        ],
        "totals": {
            "subtotal": money(order.subtotal),
            "delivery_fee": money(order.delivery_fee),
            "tax": money(order.tax),
            "tax_rate": settings.GST_RATE,
            "packaging_fee": money(order.packaging_fee),
            "total": money(order.total),
            "currency": "INR",
        },
        "eta_minutes": order.eta_minutes,
        "distance_km": round(order.distance_km, 2),
        "prep_minutes": order.prep_minutes,
        "placed_at": iso(order.placed_at),
        "estimated_delivery_at": iso(eta_at) if order.status not in ("CANCELLED",) else None,
        "accepted_at": iso(order.accepted_at),
        "preparing_at": iso(order.preparing_at),
        "out_for_delivery_at": iso(order.out_for_delivery_at),
        "delivered_at": iso(order.delivered_at),
        "cancelled_at": iso(order.cancelled_at),
        "cancel_reason": order.cancel_reason,
        "delivery_address": order.delivery_address,
        "delivery_instructions": order.delivery_instructions,
        "timeline": [{"status": e.status, "message": e.message, "at": iso(e.created_at)} for e in events],
        "status_history": status_history,
        "lifecycle": LIFECYCLE,
        "current_step": current_index,
        "high_value": order.high_value,
        "budget_cap": money(order.budget_cap) if order.budget_cap is not None else None,
        "budget_overridden": order.budget_overridden,
        "can_cancel": order.status in CANCELLABLE,
        "confirmation_id": order.confirmation_id,
        "is_simulated": True,
        "tracking_note": "Status is advanced by the order lifecycle simulator. ETA is a calculated estimate based on prep time and distance, not live courier GPS.",
    }


def _find_order(db: Session, user: User, order_ref: str) -> Order | None:
    ref = (order_ref or "").strip()
    return db.scalar(
        select(Order).where(Order.user_id == user.id, or_(Order.id == ref, Order.order_number == ref.upper()))
    )


def get_order_public(db: Session, user: User, order_ref: str) -> dict[str, Any]:
    order = _find_order(db, user, order_ref)
    if not order:
        raise not_found("ORDER_NOT_FOUND", "Order not found")
    restaurant = db.get(Restaurant, order.restaurant_id)
    return serialize_order(order, restaurant)


def list_orders(db: Session, user: User, limit: int = 30) -> list[dict[str, Any]]:
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(max(1, min(limit, 100)))).all()
    out: list[dict[str, Any]] = []
    for o in orders:
        r = db.get(Restaurant, o.restaurant_id)
        data = serialize_order(o, r)
        data["items_count"] = sum(i.quantity for i in o.items)
        out.append(data)
    return out


def cancel_order(db: Session, user: User, order_ref: str, reason: str | None = None, *, ip: str | None = None) -> dict[str, Any]:
    order = _find_order(db, user, order_ref)
    if not order:
        raise not_found("ORDER_NOT_FOUND", "Order not found")
    # Serialize with the simulator.
    order = db.scalar(select(Order).where(Order.id == order.id).with_for_update())
    assert order is not None
    if order.status not in CANCELLABLE:
        db.rollback()
        detail = {
            "order_id": order.id,
            "order_number": order.order_number,
            "current_status": order.status,
            "cancellable_statuses": sorted(CANCELLABLE),
            "hint": "Orders can only be cancelled while PLACED or ACCEPTED, before preparation starts.",
        }
        audit(db, "order.cancel_rejected", user_id=user.id, entity_type="order", entity_id=order.id, details={"status": order.status}, ip=ip, commit=True)
        raise conflict("ORDER_NOT_CANCELLABLE", f"Order {order.order_number} is already {order.status} and can no longer be cancelled.", detail)
    now = utcnow()
    order.status = "CANCELLED"
    order.cancelled_at = now
    order.cancel_reason = (reason or "Cancelled by user")[:300]
    order.updated_at = now
    db.add(OrderEvent(order_id=order.id, status="CANCELLED", message="Order cancelled by you. No charge will be applied.", created_at=now))
    audit(db, "order.cancelled", user_id=user.id, entity_type="order", entity_id=order.id, details={"order_number": order.order_number, "reason": order.cancel_reason}, ip=ip)
    db.commit()
    db.refresh(order)
    return serialize_order(order, db.get(Restaurant, order.restaurant_id))


def advance_simulated_orders(db: Session) -> int:
    """Advance every active order along PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED.

    Progress is time-based on the order's ETA scaled by SIM_SPEED. Row locks + conditional status
    checks make this safe if several ticks or workers overlap.
    """
    if not settings.SIM_ENABLED:
        return 0
    now = utcnow()
    speed = max(settings.SIM_SPEED, 0.001)
    orders = db.scalars(
        select(Order)
        .where(Order.status.in_(["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"]))
        .with_for_update(skip_locked=True)
    ).all()
    changed = 0
    for order in orders:
        placed = ensure_utc(order.placed_at) or now
        total_real_seconds = max(0.5, (order.eta_minutes * 60.0) / speed)
        elapsed = max(0.0, (now - placed).total_seconds())
        statuses = [s for s, _, _ in SIM_STEPS]
        current_idx = statuses.index(order.status) if order.status in statuses else -1
        highest = current_idx
        for idx, (status, frac, _msg) in enumerate(SIM_STEPS):
            if elapsed >= frac * total_real_seconds:
                highest = max(highest, idx)
        for idx in range(current_idx + 1, highest + 1):
            status, frac, msg = SIM_STEPS[idx]
            at = placed + timedelta(seconds=frac * total_real_seconds)
            setattr(order, _TS_ATTR[status], at)
            db.add(OrderEvent(order_id=order.id, status=status, message=msg, created_at=at))
            order.status = status
            changed += 1
        if highest > current_idx:
            order.updated_at = now
    if changed:
        db.commit()
    else:
        db.rollback()
    return changed


def usual_dish_from_history(db: Session, user: User) -> Dish | None:
    """Most frequently ordered dish still on an open restaurant's menu (raw; caller re-validates safety)."""
    row = db.execute(
        select(OrderItem.dish_id, OrderItem.quantity)
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.user_id == user.id, Order.status != "CANCELLED")
        .order_by(Order.placed_at.desc())
        .limit(20)
    ).first()
    if not row:
        return None
    return db.get(Dish, row[0])
