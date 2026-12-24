"""Cart management with backend Food Safety Shield and budget-cap enforcement.

Rules
-----
* Every mutation re-validates the affected dish and the resulting cart total.
* A cart holds dishes from one restaurant; switching requires replace_existing=true or clearing.
* budget_cap (set by the caller when the user names a budget) is enforced on every mutation,
  preview and order placement. Exceeding it requires a renewed, explicit override.
* Any cart change supersedes active preview confirmations, so stale confirmation IDs can never
  be used to place a changed order.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import settings
from ..errors import AppError, conflict, not_found, unprocessable
from ..models import Cart, CartItem, Confirmation, Dish, Restaurant, User
from ..pricing import money, q2, quote_for_lines
from ..safety_engine import (
    SafetyError,
    SafetyProfile,
    inspect_dish,
    safety_summary,
    validate_budget,
    validate_cart,
)
from .catalog import (
    address_for_city,
    distance_to_restaurant,
    effective_profile,
    restaurant_public,
)
from .users import get_default_address

MODE_ADD = "add"
MODE_SET = "set"
MODE_REMOVE = "remove"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart:
        return cart
    cart = Cart(user_id=user.id)
    db.add(cart)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    db.refresh(cart)
    return cart


def _lock_cart(db: Session, user: User) -> Cart:
    get_or_create_cart(db, user)
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id).with_for_update())
    assert cart is not None
    return cart


def load_lines(db: Session, cart: Cart) -> list[tuple[CartItem, Dish]]:
    rows = db.execute(
        select(CartItem, Dish).join(Dish, Dish.id == CartItem.dish_id).where(CartItem.cart_id == cart.id).order_by(CartItem.created_at, CartItem.dish_id)
    ).all()
    return [(ci, d) for ci, d in rows]


def cart_fingerprint(cart: Cart, lines: list[tuple[CartItem, Dish]]) -> str:
    payload = {
        "restaurant_id": cart.restaurant_id,
        "budget_cap": str(q2(cart.budget_cap)) if cart.budget_cap is not None else None,
        "items": sorted([[d.id, int(ci.quantity)] for ci, d in lines]),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def supersede_active_confirmations(db: Session, user_id: str) -> int:
    result = db.execute(
        update(Confirmation)
        .where(Confirmation.user_id == user_id, Confirmation.status == "active")
        .values(status="superseded", superseded_at=utcnow())
    )
    return int(result.rowcount or 0)


def _quote_for(db: Session, user: User, lines: list[tuple[CartItem, Dish]], cart: Cart, restaurant: Restaurant | None = None):
    addr = get_default_address(db, user)
    lines_for_quote = [(d, int(ci.quantity)) for ci, d in lines]
    if not lines_for_quote:
        return addr, None, 0.0, None
    r = restaurant or db.get(Restaurant, cart.restaurant_id or lines[0][1].restaurant_id)
    assert r is not None
    dist = distance_to_restaurant(addr, r)
    budget_cap = float(cart.budget_cap) if cart.budget_cap is not None else None
    quote = quote_for_lines(lines_for_quote, dist, budget_cap)
    return addr, r, dist, quote


def build_cart_view(db: Session, user: User, cart: Cart | None = None) -> dict[str, Any]:
    cart = cart or get_or_create_cart(db, user)
    lines = load_lines(db, cart)
    cap = money(cart.budget_cap) if cart.budget_cap is not None else None
    base: dict[str, Any] = {
        "cart_id": cart.id,
        "restaurant": None,
        "items": [],
        "totals": None,
        "eta_minutes": None,
        "delivery_estimate": None,
        "budget_cap": cap,
        "budget": {"cap": cap, "within_budget": True, "over_by": 0.0},
        "safety": {
            "status": "safe",
            "diet": user.profile.diet,
            "allergens_checked": list(user.profile.allergens or []),
            "dishes_checked": 0,
            "engine": "twiggy-safety-engine",
            "rules_version": "1.0",
        },
        "restaurant_open": False,
        "can_preview": False,
        "version": cart.version,
    }
    if not lines:
        return base

    profile = SafetyProfile.build(user.profile.diet, user.profile.allergens)
    addr, r, dist, quote = _quote_for(db, user, lines, cart)
    assert r is not None and quote is not None
    items: list[dict[str, Any]] = []
    all_safe = True
    for ci, d in lines:
        verdict = inspect_dish(d, profile)
        all_safe = all_safe and verdict.safe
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
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,
                "safety": verdict.as_dict(),
            }
        )
    totals = quote.as_dict()
    within = cap is None or float(quote.total) <= cap + 1e-9
    base.update(
        {
            "restaurant": {**restaurant_public(r), "is_accepting_orders": r.is_open},
            "items": items,
            "totals": totals,
            "eta_minutes": quote.eta_minutes,
            "delivery_estimate": {
                "eta_minutes": quote.eta_minutes,
                "prep_minutes": quote.prep_minutes,
                "travel_minutes": quote.travel_minutes,
                "distance_km": round(dist, 2),
                "note": "Estimated from preparation time and straight-line distance; not live courier tracking.",
            },
            "budget": {"cap": cap, "within_budget": within, "over_by": round(max(0.0, float(quote.total) - cap), 2) if cap is not None else 0.0},
            "safety": {
                "status": "safe" if all_safe else "attention",
                "diet": profile.diet,
                "allergens_checked": list(profile.allergens),
                "dishes_checked": len(lines),
                "engine": "twiggy-safety-engine",
                "rules_version": "1.0",
                "all_items_safe": all_safe,
            },
            "restaurant_open": bool(r.is_open),
            "can_preview": bool(r.is_open and all_safe and within),
            "version": cart.version,
        }
    )
    return base


def _rejected(db: Session, action: str, user: User, exc: AppError | SafetyError, ip: str | None, extra: dict[str, Any] | None = None) -> None:
    """Persist an audit record for a rejected mutation, then raise the typed error."""
    db.rollback()
    audit(
        db,
        action,
        user_id=user.id,
        entity_type="dish" if isinstance(exc, SafetyError) else None,
        entity_id=(exc.details or {}).get("dish_id") if isinstance(exc, SafetyError) else None,
        details={"code": exc.code, "message": exc.message, **(extra or {})},
        ip=ip,
        commit=True,
    )
    raise exc


def _safety_to_app_error(exc: SafetyError) -> AppError:
    return AppError(409, exc.code, exc.message, exc.details)


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------
def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    *,
    quantity: int = 1,
    mode: str = MODE_ADD,
    budget_cap: float | None = None,
    clear_budget_cap: bool = False,
    replace_existing: bool = False,
    override_budget: bool = False,
    ip: str | None = None,
) -> dict[str, Any]:
    dish_id = (dish_id or "").strip().upper()
    if mode not in (MODE_ADD, MODE_SET, MODE_REMOVE):
        raise unprocessable("INVALID_MODE", "mode must be one of: add, set, remove")
    if mode == MODE_REMOVE:
        quantity = 0
    elif not isinstance(quantity, int) or quantity < 0:
        raise unprocessable("INVALID_QUANTITY", "quantity must be a non-negative integer")
    if quantity > settings.MAX_ITEM_QUANTITY:
        raise unprocessable("QUANTITY_LIMIT", f"Maximum quantity per dish is {settings.MAX_ITEM_QUANTITY}")
    if mode == MODE_ADD and quantity < 1:
        raise unprocessable("INVALID_QUANTITY", "quantity must be at least 1 when adding to cart")

    cart = _lock_cart(db, user)
    dish = db.get(Dish, dish_id)
    if not dish:
        db.rollback()
        raise not_found("DISH_NOT_FOUND", f"Dish {dish_id} was not found")
    lines = load_lines(db, cart)
    existing = next((ci for ci, d in lines if d.id == dish.id), None)

    if mode == MODE_REMOVE:
        effective_qty = 0
    elif mode == MODE_SET:
        effective_qty = quantity
    else:
        effective_qty = (existing.quantity if existing else 0) + quantity
    if effective_qty > settings.MAX_ITEM_QUANTITY:
        db.rollback()
        raise unprocessable("QUANTITY_LIMIT", f"Maximum quantity per dish is {settings.MAX_ITEM_QUANTITY}")

    if effective_qty <= 0 and not existing:
        db.rollback()
        raise not_found("CART_ITEM_NOT_FOUND", f"Dish {dish.id} is not in your cart")

    restaurant = db.get(Restaurant, dish.restaurant_id)
    assert restaurant is not None

    # New budget cap semantics: provided value sets the cap, clear_budget_cap removes it,
    # otherwise the existing cap is kept.
    new_cap_dec: Decimal | None = q2(cart.budget_cap) if cart.budget_cap is not None else None
    if clear_budget_cap:
        new_cap_dec = None
    elif budget_cap is not None:
        if budget_cap <= 0 or budget_cap > 100000:
            db.rollback()
            raise unprocessable("INVALID_BUDGET", "budget_cap must be between 1 and 100000")
        new_cap_dec = q2(budget_cap)

    # Safety + availability checks for anything being added or increased.
    if effective_qty > 0:
        profile = effective_profile(user.profile)
        verdict = inspect_dish(dish, profile)
        if not verdict.safe:
            code = verdict.codes[0]
            msg = verdict.reasons[0] if verdict.reasons else "This dish is not safe for your profile"
            _rejected(
                db, "cart.add_rejected", user,
                AppError(409, code, msg, {"dish_id": dish.id, "dish_name": dish.name, "reasons": verdict.reasons, "codes": verdict.codes, "matched_allergens": verdict.matched_allergens}),
                ip, {"dish_id": dish.id},
            )
        if not restaurant.is_open:
            _rejected(
                db, "cart.add_rejected", user,
                conflict("RESTAURANT_CLOSED", f"{restaurant.name} is currently closed and cannot accept orders.", {"restaurant_id": restaurant.id, "restaurant_name": restaurant.name}),
                ip,
            )

    # Single-restaurant cart rule.
    other_lines = [(ci, d) for ci, d in lines if d.restaurant_id != dish.restaurant_id]
    replace_triggered = False
    if effective_qty > 0 and other_lines:
        if replace_existing:
            replace_triggered = True
        else:
            current = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else db.get(Restaurant, other_lines[0][1].restaurant_id)
            db.rollback()
            raise conflict(
                "CART_RESTAURANT_MISMATCH",
                f"Your cart has items from {current.name if current else 'another restaurant'}. Clear the cart or set replace_existing=true to start a new cart from {restaurant.name}.",
                {
                    "current_restaurant": {"id": current.id, "name": current.name} if current else None,
                    "requested_restaurant": {"id": restaurant.id, "name": restaurant.name},
                    "hint": "Ask the user before replacing their existing cart.",
                },
            )

    # Build the simulated post-change cart.
    new_lines: list[tuple[Dish, int]] = []
    for ci, d in lines:
        if replace_triggered:
            continue
        if d.id == dish.id:
            continue
        new_lines.append((d, int(ci.quantity)))
    if effective_qty > 0:
        new_lines.append((dish, effective_qty))
    if len(new_lines) > settings.MAX_CART_DISTINCT_ITEMS:
        db.rollback()
        raise unprocessable("CART_LIMIT", f"A cart can hold at most {settings.MAX_CART_DISTINCT_ITEMS} different dishes")
    if replace_triggered:
        new_cap_dec = q2(budget_cap) if (budget_cap is not None and not clear_budget_cap) else None

    addr = get_default_address(db, user)
    sim_cart = Cart(restaurant_id=new_lines[0][0].restaurant_id if new_lines else None, budget_cap=new_cap_dec)
    final_restaurant = restaurant if effective_qty > 0 else None
    if new_lines:
        final_restaurant = db.get(Restaurant, new_lines[0][0].restaurant_id)
    sim_dist = distance_to_restaurant(addr, final_restaurant) if final_restaurant else 0.0
    sim_quote = quote_for_lines(new_lines, sim_dist, float(new_cap_dec) if new_cap_dec is not None else None) if new_lines else None

    # The budget cap is enforced unless the caller passes override_budget=true. That flag is only
    # honoured after the user explicitly consented to exceed the cap (the agent asks first); the
    # cap itself is kept on the cart, and preview_order/place_order still require explicit override
    # flags, so the order cannot be placed without a renewed, recorded confirmation.
    if sim_quote is not None and new_cap_dec is not None and not override_budget:
        violation = validate_budget(float(sim_quote.total), float(new_cap_dec), overridden=False)
        if violation:
            details = {
                **violation,
                "breakdown": sim_quote.as_dict(),
                "hint": "Suggest a cheaper option or a smaller quantity; only override the budget after explicit user consent.",
            }
            _rejected(db, "cart.add_rejected", user, AppError(409, "BUDGET_EXCEEDED", violation["message"], details), ip)

    # Apply.
    try:
        if replace_triggered:
            for ci, _ in lines:
                db.delete(ci)
            db.flush()
        if effective_qty <= 0:
            if existing is not None:
                db.delete(existing)
        elif existing is not None:
            existing.quantity = effective_qty
            existing.updated_at = utcnow()
        else:
            db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=effective_qty))

        if sim_quote is None:
            cart.restaurant_id = None
            cart.budget_cap = None
        else:
            cart.restaurant_id = final_restaurant.id if final_restaurant else None
            cart.budget_cap = new_cap_dec
        cart.version += 1
        cart.updated_at = utcnow()
        superseded = supersede_active_confirmations(db, user.id)
        action = "cart.item_added" if mode == MODE_ADD and effective_qty > 0 else ("cart.item_updated" if effective_qty > 0 else "cart.item_removed")
        audit(
            db, action, user_id=user.id, entity_type="dish", entity_id=dish.id,
            details={"quantity": effective_qty, "mode": mode, "budget_cap": float(new_cap_dec) if new_cap_dec is not None else None, "superseded_confirmations": superseded},
            ip=ip,
        )
        db.commit()
    except SafetyError as exc:  # pragma: no cover - defensive
        _rejected(db, "cart.add_rejected", user, _safety_to_app_error(exc), ip)
    return build_cart_view(db, user, cart)


def set_cart_quantity(db: Session, user: User, dish_id: str, quantity: int, *, ip: str | None = None) -> dict[str, Any]:
    return add_to_cart(db, user, dish_id, quantity=quantity, mode=MODE_SET, ip=ip)


def remove_cart_item(db: Session, user: User, dish_id: str, *, ip: str | None = None) -> dict[str, Any]:
    return add_to_cart(db, user, dish_id, mode=MODE_REMOVE, ip=ip)


def clear_cart(db: Session, user: User, *, ip: str | None = None) -> dict[str, Any]:
    cart = _lock_cart(db, user)
    lines = load_lines(db, cart)
    for ci, _ in lines:
        db.delete(ci)
    cart.restaurant_id = None
    cart.budget_cap = None
    cart.version += 1
    cart.updated_at = utcnow()
    superseded = supersede_active_confirmations(db, user.id)
    audit(db, "cart.cleared", user_id=user.id, details={"items_removed": len(lines), "superseded_confirmations": superseded}, ip=ip)
    db.commit()
    return build_cart_view(db, user, cart)


def replace_cart_item(
    db: Session,
    user: User,
    from_dish_id: str,
    to_dish_id: str,
    quantity: int | None = None,
    *,
    ip: str | None = None,
) -> dict[str, Any]:
    from_id, to_id = from_dish_id.strip().upper(), to_dish_id.strip().upper()
    cart = _lock_cart(db, user)
    lines = load_lines(db, cart)
    from_item = next((ci for ci, d in lines if d.id == from_id), None)
    if not from_item:
        db.rollback()
        raise not_found("CART_ITEM_NOT_FOUND", f"Dish {from_id} is not in your cart")
    old_dish = next(d for ci, d in lines if ci.id == from_item.id)
    new_dish = db.get(Dish, to_id)
    if not new_dish:
        db.rollback()
        raise not_found("DISH_NOT_FOUND", f"Dish {to_id} was not found")
    if to_id == from_id:
        db.rollback()
        return build_cart_view(db, user, cart)
    qty = int(from_item.quantity if quantity is None else quantity)
    if qty < 1 or qty > settings.MAX_ITEM_QUANTITY:
        db.rollback()
        raise unprocessable("INVALID_QUANTITY", f"quantity must be between 1 and {settings.MAX_ITEM_QUANTITY}")

    verdict = inspect_dish(new_dish, effective_profile(user.profile))
    new_restaurant = db.get(Restaurant, new_dish.restaurant_id)
    assert new_restaurant is not None
    if not verdict.safe:
        _rejected(db, "cart.replace_rejected", user, AppError(409, verdict.codes[0], verdict.reasons[0], {"dish_id": new_dish.id, "reasons": verdict.reasons, "codes": verdict.codes}), ip)
    if not new_restaurant.is_open:
        _rejected(db, "cart.replace_rejected", user, conflict("RESTAURANT_CLOSED", f"{new_restaurant.name} is currently closed.", {"restaurant_id": new_restaurant.id}), ip)

    others = [(ci, d) for ci, d in lines if ci.id != from_item.id]
    if any(d.restaurant_id != new_dish.restaurant_id for _, d in others):
        db.rollback()
        raise conflict(
            "CART_RESTAURANT_MISMATCH",
            "That replacement is from a different restaurant than your other cart items. Clear the cart first or replace all items.",
            {"requested_restaurant": {"id": new_restaurant.id, "name": new_restaurant.name}},
        )

    other_same = next((ci for ci, d in others if d.id == new_dish.id), None)
    new_lines: list[tuple[Dish, int]] = []
    for ci, d in others:
        if other_same is not None and ci.id == other_same.id:
            continue
        new_lines.append((d, int(ci.quantity)))
    combined_qty = qty + (int(other_same.quantity) if other_same is not None else 0)
    if combined_qty > settings.MAX_ITEM_QUANTITY:
        db.rollback()
        raise unprocessable("QUANTITY_LIMIT", f"Maximum quantity per dish is {settings.MAX_ITEM_QUANTITY}")
    new_lines.append((new_dish, combined_qty))

    addr = get_default_address(db, user)
    dist = distance_to_restaurant(addr, new_restaurant)
    cap = float(cart.budget_cap) if cart.budget_cap is not None else None
    quote = quote_for_lines(new_lines, dist, cap)
    if cap is not None:
        violation = validate_budget(float(quote.total), cap)
        if violation:
            _rejected(db, "cart.replace_rejected", user, AppError(409, "BUDGET_EXCEEDED", violation["message"], {**violation, "breakdown": quote.as_dict()}), ip)

    db.delete(from_item)
    db.flush()
    if other_same is not None:
        other_same.quantity = combined_qty
        other_same.updated_at = utcnow()
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=new_dish.id, quantity=combined_qty))
    cart.restaurant_id = new_restaurant.id
    cart.version += 1
    cart.updated_at = utcnow()
    superseded = supersede_active_confirmations(db, user.id)
    audit(
        db, "cart.item_replaced", user_id=user.id, entity_type="dish", entity_id=new_dish.id,
        details={"from_dish_id": old_dish.id, "to_dish_id": new_dish.id, "quantity": combined_qty, "superseded_confirmations": superseded}, ip=ip,
    )
    db.commit()
    return build_cart_view(db, user, cart)
