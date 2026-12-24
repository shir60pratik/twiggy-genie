"""Order preview + confirmation-ID security + transactional order placement.

preview_order
  * validates the authenticated user's cart (safety, availability, budget, totals)
  * mints a unique, server-stored, user-bound, expiring confirmation ID
  * binds it to a SHA-256 fingerprint of the cart, the address/instructions and the calculated total

place_order
  * requires the confirmation ID, verifies ownership, expiry, single-use and an unchanged cart
  * revalidates safety and availability, recomputes totals, enforces high-value + budget override acks
  * atomically creates the order and consumes the confirmation under row locks
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import settings
from ..errors import AppError, conflict, not_found, unprocessable
from ..models import Address, Cart, Confirmation, Dish, Order, OrderEvent, OrderItem, Restaurant, User
from ..pricing import money, q2, quote_for_lines
from ..safety_engine import SafetyProfile, inspect_dish, validate_budget, validate_cart
from .cart import cart_fingerprint, load_lines, supersede_active_confirmations
from .catalog import distance_to_restaurant, restaurant_public
from .orders import generate_order_number, serialize_order
from .users import address_public, get_default_address, get_owned_address

_PRIMARY_CODE_ORDER = ["ALLERGEN_UNVERIFIED", "ALLERGEN_CONFLICT", "DIET_CONFLICT", "DISH_DATA_INVALID"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def iso(dt: datetime) -> str:
    return ensure_utc(dt).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _primary_violation_code(violations: list[dict[str, Any]]) -> str:
    codes = {c for v in violations for c in v.get("codes", [])}
    for code in _PRIMARY_CODE_ORDER:
        if code in codes:
            return code
    return "SAFETY_VIOLATION"


def _safe_reject(db: Session, user: User, action: str, exc: AppError, ip: str | None, extra: dict[str, Any] | None = None) -> None:
    db.rollback()
    audit(db, action, user_id=user.id, entity_type="confirmation" if "CONFIRMATION" in exc.code else "order", details={"code": exc.code, **(extra or {})}, ip=ip, commit=True)
    raise exc


def _confirmation_items(lines: list[tuple[Any, Dish]], profile: SafetyProfile) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for ci, d in lines:
        verdict = inspect_dish(d, profile)
        items.append(
            {
                "dish_id": d.id,
                "name": d.name,
                "quantity": int(ci.quantity),
                "unit_price": money(d.price),
                "line_total": money(q2(d.price) * int(ci.quantity)),
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": list(d.allergens or []),
                "safety": verdict.as_dict(),
            }
        )
    return items


# ---------------------------------------------------------------------------
# preview_order
# ---------------------------------------------------------------------------
def preview_order(
    db: Session,
    user: User,
    *,
    address_id: str | None = None,
    delivery_instructions: str | None = None,
    accept_budget_override: bool = False,
    ip: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id).with_for_update())
    if not cart:
        raise conflict("EMPTY_CART", "Your cart is empty. Add a dish before previewing an order.")
    lines = load_lines(db, cart)
    if not lines:
        db.rollback()
        raise conflict("EMPTY_CART", "Your cart is empty. Add a dish before previewing an order.")

    profile = SafetyProfile.build(user.profile.diet, user.profile.allergens)
    violations = validate_cart([(d, int(ci.quantity)) for ci, d in lines], profile)
    if violations:
        code = _primary_violation_code(violations)
        _safe_reject(
            db, user, "preview.rejected",
            AppError(409, code, violations[0]["reasons"][0] if violations[0].get("reasons") else "Your cart failed a safety check.", {"violations": violations}),
            ip, {"cart_id": cart.id},
        )

    restaurant = db.get(Restaurant, lines[0][1].restaurant_id)
    assert restaurant is not None
    if not restaurant.is_open:
        _safe_reject(
            db, user, "preview.rejected",
            conflict("RESTAURANT_CLOSED", f"{restaurant.name} is currently closed and cannot accept orders.", {"restaurant_id": restaurant.id, "restaurant_name": restaurant.name}),
            ip, {"cart_id": cart.id},
        )

    address: Address = get_owned_address(db, user, address_id) if address_id else get_default_address(db, user)
    instructions = (delivery_instructions or "").strip()[:300] or None
    distance = distance_to_restaurant(address, restaurant)
    cap = float(cart.budget_cap) if cart.budget_cap is not None else None
    quote = quote_for_lines([(d, int(ci.quantity)) for ci, d in lines], distance, cap)
    total = float(quote.total)

    budget_violation = validate_budget(total, cap, overridden=accept_budget_override)
    if budget_violation:
        _safe_reject(
            db, user, "preview.rejected",
            AppError(409, "BUDGET_EXCEEDED", budget_violation["message"], {
                "budget_cap": cap, "total": total, "over_by": budget_violation["over_by"], "breakdown": quote.as_dict(),
                "hint": "Tell the user the total is above their budget and ask if they still want to proceed. Only then call preview_order again with accept_budget_override=true.",
            }),
            ip, {"cart_id": cart.id, "budget_cap": cap, "total": total},
        )

    over_budget = bool(cap is not None and total > cap + 1e-9)
    high_value = bool(total > settings.HIGH_VALUE_THRESHOLD + 1e-9)

    supersede_active_confirmations(db, user.id)

    confirmation_id = "cfm_" + secrets.token_urlsafe(24)
    expires_at = now + timedelta(seconds=settings.CONFIRMATION_TTL_SECONDS)
    conf = Confirmation(
        id=confirmation_id,
        user_id=user.id,
        cart_id=cart.id,
        cart_fingerprint=cart_fingerprint(cart, lines),
        restaurant_id=restaurant.id,
        address_id=address.id,
        delivery_instructions=instructions,
        subtotal=quote.subtotal,
        delivery_fee=quote.delivery_fee,
        tax=quote.tax,
        packaging_fee=quote.packaging_fee,
        total=quote.total,
        eta_minutes=quote.eta_minutes,
        distance_km=distance,
        prep_minutes=quote.prep_minutes,
        budget_cap=q2(cap) if cap is not None else None,
        budget_overridden=over_budget,
        high_value=high_value,
        status="active",
        created_at=now,
        expires_at=expires_at,
    )
    db.add(conf)
    audit(
        db, "preview.created", user_id=user.id, entity_type="confirmation", entity_id=confirmation_id,
        details={"total": total, "high_value": high_value, "budget_cap": cap, "budget_overridden": over_budget, "restaurant_id": restaurant.id, "expires_at": iso(expires_at)},
        ip=ip,
    )
    db.commit()

    next_step = "Show this preview to the user and ask them to confirm. Only call place_order with this confirmation_id after explicit confirmation."
    if high_value:
        next_step = (
            f"This total (Rs {total:.2f}) is above Rs {settings.HIGH_VALUE_THRESHOLD:.0f}. After the user's first yes you MUST ask them to confirm "
            "the high-value total a second time, then call place_order with acknowledge_high_value=true."
        )
    if over_budget:
        next_step = (
            f"This total (Rs {total:.2f}) is above the user's Rs {cap:.2f} budget and they have accepted a budget override. "
            "Confirm explicitly before placing; place_order also needs acknowledge_budget_override=true."
        )

    return {
        "ok": True,
        "confirmation_id": confirmation_id,
        "status": "active",
        "created_at": iso(now),
        "expires_at": iso(expires_at),
        "expires_in_seconds": settings.CONFIRMATION_TTL_SECONDS,
        "high_value": high_value,
        "requires_high_value_confirmation": high_value,
        "high_value_threshold": settings.HIGH_VALUE_THRESHOLD,
        "budget": {
            "cap": cap,
            "over_budget": over_budget,
            "override_used": over_budget,
            "requires_budget_override_ack": over_budget,
            "over_by": round(max(0.0, total - cap), 2) if cap is not None else 0.0,
        },
        "restaurant": {**restaurant_public(restaurant), "is_accepting_orders": restaurant.is_open},
        "address": address_public(address),
        "delivery_instructions": instructions,
        "items": _confirmation_items(lines, profile),
        "totals": quote.as_dict(),
        "eta_minutes": quote.eta_minutes,
        "delivery_estimate": {
            "eta_minutes": quote.eta_minutes,
            "prep_minutes": quote.prep_minutes,
            "travel_minutes": quote.travel_minutes,
            "distance_km": round(distance, 2),
            "note": "Estimated from preparation time and straight-line distance; not live courier tracking.",
        },
        "safety": {
            "status": "safe",
            "diet": profile.diet,
            "allergens_checked": list(profile.allergens),
            "dishes_checked": len(lines),
            "engine": "twiggy-safety-engine",
            "note": "Every item was re-validated against your dietary and allergen profile.",
        },
        "next_step": next_step,
        "confirmation_required": True,
    }


# ---------------------------------------------------------------------------
# place_order
# ---------------------------------------------------------------------------
def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    *,
    acknowledge_high_value: bool = False,
    acknowledge_budget_override: bool = False,
    ip: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    cid = (confirmation_id or "").strip()
    if not cid:
        raise unprocessable("CONFIRMATION_REQUIRED", "A confirmation_id from preview_order is required to place an order.")

    conf = db.scalar(select(Confirmation).where(Confirmation.id == cid).with_for_update())
    if conf is None or conf.user_id != user.id:
        _safe_reject(
            db, user, "order.place_rejected",
            not_found("CONFIRMATION_NOT_FOUND", "This confirmation ID is not valid for your account. Create a new order preview."),
            ip, {"confirmation_id": cid[:16], "reason": "not_found_or_wrong_owner"},
        )
    assert conf is not None

    if conf.status == "consumed":
        _safe_reject(db, user, "order.place_rejected", conflict("CONFIRMATION_ALREADY_USED", "This confirmation was already used to place an order.", {"confirmation_id": cid, "order_id": conf.order_id}), ip, {"confirmation_id": cid})
    if conf.status == "superseded":
        _safe_reject(db, user, "order.place_rejected", conflict("CONFIRMATION_SUPERSEDED", "This confirmation was replaced by a newer preview. Use the latest confirmation instead.", {"confirmation_id": cid}), ip, {"confirmation_id": cid})
    if conf.status == "expired" or ensure_utc(conf.expires_at) <= now:
        if conf.status != "expired":
            # Persist the terminal status before _safe_reject rolls back the failed placement attempt.
            conf.status = "expired"
            db.commit()
        _safe_reject(db, user, "order.place_rejected", conflict("CONFIRMATION_EXPIRED", "This confirmation has expired. Preview the order again and ask the user to confirm.", {"confirmation_id": cid, "expired_at": iso(conf.expires_at)}), ip, {"confirmation_id": cid})

    cart = db.scalar(select(Cart).where(Cart.user_id == user.id).with_for_update())
    lines = load_lines(db, cart) if cart else []
    if not cart or not lines:
        _safe_reject(db, user, "order.place_rejected", conflict("CONFIRMATION_CART_CHANGED", "Your cart changed after this preview (it is now empty). Please preview again.", {"confirmation_id": cid, "reason": "empty_cart"}), ip, {"confirmation_id": cid})
    assert cart is not None

    current_fp = cart_fingerprint(cart, lines)
    if current_fp != conf.cart_fingerprint:
        _safe_reject(
            db, user, "order.place_rejected",
            conflict("CONFIRMATION_CART_CHANGED", "Your cart changed after this preview, so this confirmation is no longer valid. Show the user a fresh preview before placing the order.", {"confirmation_id": cid}),
            ip, {"confirmation_id": cid, "reason": "fingerprint_mismatch"},
        )

    # Revalidate safety with the user's *current* profile.
    profile = SafetyProfile.build(user.profile.diet, user.profile.allergens)
    violations = validate_cart([(d, int(ci.quantity)) for ci, d in lines], profile)
    if violations:
        code = _primary_violation_code(violations)
        _safe_reject(db, user, "order.place_rejected", AppError(409, code, violations[0]["reasons"][0] if violations[0].get("reasons") else "Safety validation failed.", {"violations": violations}), ip, {"confirmation_id": cid})

    restaurant = db.get(Restaurant, conf.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        _safe_reject(
            db, user, "order.place_rejected",
            conflict("RESTAURANT_CLOSED", f"{restaurant.name if restaurant else 'The restaurant'} is no longer accepting orders.", {"restaurant_id": conf.restaurant_id}),
            ip, {"confirmation_id": cid},
        )
    assert restaurant is not None

    # Recompute the quote from live data; prices, fees or totals must match the confirmed snapshot.
    quote = quote_for_lines([(d, int(ci.quantity)) for ci, d in lines], float(conf.distance_km), float(conf.budget_cap) if conf.budget_cap is not None else None)
    if (
        abs(float(quote.total) - float(conf.total)) > 0.005
        or abs(float(quote.subtotal) - float(conf.subtotal)) > 0.005
        or abs(float(quote.delivery_fee) - float(conf.delivery_fee)) > 0.005
        or quote.eta_minutes != conf.eta_minutes
    ):
        _safe_reject(
            db, user, "order.place_rejected",
            conflict("CONFIRMATION_CART_CHANGED", "Prices or delivery details changed after this preview. Please preview again.", {"confirmation_id": cid, "previous_total": float(conf.total), "current_total": float(quote.total)}),
            ip, {"confirmation_id": cid, "reason": "price_mismatch"},
        )

    cap = float(conf.budget_cap) if conf.budget_cap is not None else None
    if cap is not None and float(quote.total) > cap + 1e-9:
        if not conf.budget_overridden:
            _safe_reject(db, user, "order.place_rejected", conflict("BUDGET_EXCEEDED", "Order total exceeds the agreed budget.", {"budget_cap": cap, "total": float(quote.total)}), ip, {"confirmation_id": cid})
        if not acknowledge_budget_override:
            _safe_reject(
                db, user, "order.place_rejected",
                conflict("BUDGET_OVERRIDE_ACK_REQUIRED", "The user agreed to go over budget; retry with acknowledge_budget_override=true after explicit confirmation.", {"budget_cap": cap, "total": float(quote.total), "confirmation_id": cid}),
                ip, {"confirmation_id": cid},
            )

    if conf.high_value and not acknowledge_high_value:
        _safe_reject(
            db, user, "order.place_rejected",
            conflict("HIGH_VALUE_ACK_REQUIRED", f"This order is above Rs {settings.HIGH_VALUE_THRESHOLD:.0f}. Ask the user to confirm the total a second time, then retry with acknowledge_high_value=true.", {"total": float(quote.total), "threshold": settings.HIGH_VALUE_THRESHOLD, "confirmation_id": cid}),
            ip, {"confirmation_id": cid},
        )

    address = db.get(Address, conf.address_id) if conf.address_id else None
    if address is None or address.user_id != user.id:
        address = get_default_address(db, user)
    address_snapshot = {
        "label": address.label, "line1": address.line1, "area": address.area, "city": address.city, "lat": address.lat, "lng": address.lng,
    }

    order = Order(
        order_number=generate_order_number(db),
        user_id=user.id,
        restaurant_id=restaurant.id,
        confirmation_id=conf.id,
        status="PLACED",
        subtotal=quote.subtotal,
        delivery_fee=quote.delivery_fee,
        tax=quote.tax,
        packaging_fee=quote.packaging_fee,
        total=quote.total,
        budget_cap=conf.budget_cap,
        budget_overridden=bool(conf.budget_overridden and cap is not None and float(quote.total) > cap + 1e-9),
        high_value=bool(conf.high_value),
        eta_minutes=conf.eta_minutes,
        distance_km=conf.distance_km,
        prep_minutes=conf.prep_minutes,
        delivery_address=address_snapshot,
        delivery_instructions=conf.delivery_instructions,
        placed_at=now,
        updated_at=now,
    )
    for ci, d in lines:
        order.items.append(
            OrderItem(
                dish_id=d.id,
                name=d.name,
                quantity=int(ci.quantity),
                unit_price=q2(d.price),
                line_total=q2(q2(d.price) * int(ci.quantity)),
                veg_type=d.veg_type,
                jain_friendly=bool(d.jain_friendly),
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                prep_minutes=d.prep_minutes,
            )
        )
    order.events.append(OrderEvent(status="PLACED", message="Order placed. Waiting for the restaurant to accept.", created_at=now))
    db.add(order)
    db.flush()

    # Consume confirmation atomically with order creation.
    result = db.execute(
        update(Confirmation)
        .where(Confirmation.id == conf.id, Confirmation.status == "active", Confirmation.consumed_at.is_(None))
        .values(status="consumed", consumed_at=now, order_id=order.id)
    )
    if (result.rowcount or 0) != 1:
        db.rollback()
        raise conflict("CONFIRMATION_ALREADY_USED", "This confirmation has already been used.")

    # Clear the cart and invalidate any other outstanding confirmations.
    for ci, _ in lines:
        db.delete(ci)
    db.flush()
    cart.restaurant_id = None
    cart.budget_cap = None
    cart.version += 1
    cart.updated_at = now
    supersede_active_confirmations(db, user.id)

    audit(
        db, "order.placed", user_id=user.id, entity_type="order", entity_id=order.id,
        details={
            "order_number": order.order_number, "confirmation_id": conf.id, "restaurant_id": restaurant.id,
            "total": float(quote.total), "high_value": order.high_value, "budget_overridden": order.budget_overridden,
            "items": [{"dish_id": d.id, "quantity": int(ci.quantity)} for ci, d in lines],
        },
        ip=ip,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("CONFIRMATION_ALREADY_USED", "This confirmation has already been used.")
    db.refresh(order)
    return serialize_order(order, restaurant)
