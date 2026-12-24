"""User, profile, address, favourite and preference-memory services."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..errors import conflict, not_found, unprocessable
from ..models import Address, Dish, Favorite, Order, OrderItem, Profile, Restaurant, User
from ..pricing import CITIES, CITY_CENTERS, money
from ..safety_engine import SafetyProfile, inspect_dish, normalize_allergens
from ..security import hash_password


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_city(city: str | None) -> str:
    if not city:
        return "Bengaluru"
    for c in CITIES:
        if c.lower() == city.strip().lower():
            return c
    raise unprocessable("INVALID_CITY", f"We currently deliver in: {', '.join(CITIES)}", {"supported_cities": CITIES})


def address_public(addr: Address) -> dict[str, Any]:
    return {
        "id": addr.id,
        "label": addr.label,
        "line1": addr.line1,
        "area": addr.area,
        "city": addr.city,
        "lat": addr.lat,
        "lng": addr.lng,
        "is_default": addr.is_default,
    }


def profile_public(profile: Profile) -> dict[str, Any]:
    return {
        "diet": profile.diet,
        "allergens": list(profile.allergens or []),
        "city": profile.city,
        "budget": money(profile.budget) if profile.budget is not None else None,
        "spice_preference": profile.spice_preference,
        "favourite_cuisines": list(profile.favourite_cuisines or []),
    }


def user_public(user: User) -> dict[str, Any]:
    profile = user.profile
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "is_eval": user.is_eval,
        "created_at": iso(user.created_at),
        "profile": profile_public(profile) if profile else None,
        "addresses": [address_public(a) for a in sorted(user.addresses, key=lambda a: (not a.is_default, a.created_at))],
    }


def safety_profile(profile: Profile) -> SafetyProfile:
    return SafetyProfile.build(profile.diet, profile.allergens)


def default_address_for_city(city: str, *, name: str | None = None) -> Address:
    lat, lng = CITY_CENTERS[city]
    return Address(
        label="Home",
        line1=f"Central {city}" if not name else name,
        area=city,
        city=city,
        lat=lat,
        lng=lng,
        is_default=True,
    )


def create_user(
    db: Session,
    *,
    name: str,
    email: str,
    password: str,
    city: str | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    budget: float | None = None,
    is_eval: bool = False,
    role: str = "customer",
) -> User:
    email_norm = email.strip().lower()
    if db.scalar(select(User).where(User.email == email_norm)):
        raise conflict("EMAIL_TAKEN", "An account with this email already exists")
    city_name = canonical_city(city)
    user = User(
        email=email_norm,
        name=name.strip()[:120],
        password_hash=hash_password(password),
        is_eval=is_eval,
        role=role,
    )
    user.profile = Profile(
        diet=diet or "nonveg",
        allergens=normalize_allergens(allergens),
        city=city_name,
        budget=Decimal(str(budget)).quantize(Decimal("0.01")) if budget is not None else None,
        favourite_cuisines=[],
    )
    user.addresses.append(default_address_for_city(city_name))
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_eval_user(db: Session, *, diet: str, allergens: list[str], city: str, budget: float | None) -> User:
    """Fresh isolated user for evaluation. No hardcoded credentials, no shared state."""
    city_name = canonical_city(city)
    token = secrets.token_hex(8)
    user = create_user(
        db,
        name=f"Eval {city_name} {token[:4]}",
        email=f"eval+{token}@eval.twiggy.local",
        password=secrets.token_urlsafe(24),
        city=city_name,
        diet=diet,
        allergens=allergens,
        budget=budget,
        is_eval=True,
    )
    return user


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def refresh_user(db: Session, user: User) -> User:
    return db.scalar(
        select(User)
        .where(User.id == user.id)
        .options(joinedload(User.profile), joinedload(User.addresses))
        .execution_options(populate_existing=True)
    ) or user


def update_profile(db: Session, user: User, data: dict[str, Any]) -> User:
    profile = user.profile
    if data.get("name") is not None:
        user.name = str(data["name"]).strip()[:120]
    if data.get("city") is not None:
        profile.city = canonical_city(data["city"])
    if data.get("diet") is not None:
        profile.diet = data["diet"]
    if data.get("allergens") is not None:
        profile.allergens = normalize_allergens(data["allergens"])
    if data.get("clear_budget"):
        profile.budget = None
    elif data.get("budget") is not None:
        profile.budget = Decimal(str(data["budget"])).quantize(Decimal("0.01"))
    if "spice_preference" in data and data.get("spice_preference") is not None:
        profile.spice_preference = int(data["spice_preference"])
    if data.get("favourite_cuisines") is not None:
        profile.favourite_cuisines = [c.strip()[:60] for c in data["favourite_cuisines"] if c.strip()][:10]
    profile.updated_at = utcnow()
    db.commit()
    return refresh_user(db, user)


def get_default_address(db: Session, user: User) -> Address:
    addr = db.scalar(
        select(Address).where(Address.user_id == user.id).order_by(Address.is_default.desc(), Address.created_at.asc()).limit(1)
    )
    if addr:
        return addr
    addr = default_address_for_city(user.profile.city)
    addr.user_id = user.id
    db.add(addr)
    db.commit()
    db.refresh(addr)
    return addr


def get_owned_address(db: Session, user: User, address_id: str) -> Address:
    addr = db.scalar(select(Address).where(Address.id == address_id, Address.user_id == user.id))
    if not addr:
        raise not_found("ADDRESS_NOT_FOUND", "Address not found")
    return addr


def add_address(db: Session, user: User, data: dict[str, Any]) -> Address:
    city = canonical_city(data.get("city"))
    lat, lng = data.get("lat"), data.get("lng")
    if (lat is None) != (lng is None):
        raise unprocessable("INVALID_COORDINATES", "Provide both lat and lng, or neither")
    if lat is None or lng is None:
        lat, lng = CITY_CENTERS[city]
    existing = db.scalars(select(Address).where(Address.user_id == user.id)).all()
    make_default = bool(data.get("is_default")) or not existing
    if make_default:
        for a in existing:
            a.is_default = False
    addr = Address(
        user_id=user.id,
        label=data.get("label") or "Home",
        line1=data["line1"],
        area=data.get("area") or "",
        city=city,
        lat=float(lat),
        lng=float(lng),
        is_default=make_default,
    )
    db.add(addr)
    db.commit()
    db.refresh(addr)
    return addr


def update_address(db: Session, user: User, address_id: str, data: dict[str, Any]) -> Address:
    addr = get_owned_address(db, user, address_id)
    if data.get("city") is not None:
        addr.city = canonical_city(data["city"])
    for field in ("label", "line1", "area"):
        if data.get(field) is not None:
            setattr(addr, field, data[field])
    if data.get("lat") is not None:
        addr.lat = float(data["lat"])
    if data.get("lng") is not None:
        addr.lng = float(data["lng"])
    if data.get("is_default") is True:
        others = db.scalars(select(Address).where(Address.user_id == user.id, Address.id != addr.id)).all()
        for a in others:
            a.is_default = False
        addr.is_default = True
    db.commit()
    db.refresh(addr)
    return addr


def delete_address(db: Session, user: User, address_id: str) -> None:
    addr = get_owned_address(db, user, address_id)
    count = db.scalar(select(func.count()).select_from(Address).where(Address.user_id == user.id)) or 0
    if count <= 1:
        raise conflict("LAST_ADDRESS", "You need at least one delivery address")
    was_default = addr.is_default
    db.delete(addr)
    db.flush()
    if was_default:
        replacement = db.scalar(select(Address).where(Address.user_id == user.id).order_by(Address.created_at.asc()).limit(1))
        if replacement:
            replacement.is_default = True
    db.commit()


def _favorite_item(dish: Dish, restaurant: Restaurant, profile: SafetyProfile) -> dict[str, Any]:
    verdict = inspect_dish(dish, profile)
    return {
        "dish_id": dish.id,
        "name": dish.name,
        "price": money(dish.price),
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": list(dish.allergens or []),
        "rating": dish.rating,
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "is_open": restaurant.is_open,
            "rating": restaurant.rating,
        },
        "safety": verdict.as_dict(),
    }


def list_favorites(db: Session, user: User) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Favorite, Dish, Restaurant)
        .join(Dish, Dish.id == Favorite.dish_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Favorite.user_id == user.id)
        .order_by(Favorite.created_at.desc())
    ).all()
    profile = safety_profile(user.profile)
    return [_favorite_item(dish, restaurant, profile) for _, dish, restaurant in rows]


def add_favorite(db: Session, user: User, dish_id: str) -> list[dict[str, Any]]:
    dish = db.get(Dish, dish_id.strip().upper())
    if not dish:
        raise not_found("DISH_NOT_FOUND", f"Dish {dish_id} was not found")
    verdict = inspect_dish(dish, safety_profile(user.profile))
    if not verdict.safe:
        raise conflict(verdict.codes[0], verdict.reasons[0], {"dish_id": dish.id, "reasons": verdict.reasons})
    if not db.scalar(select(Favorite).where(Favorite.user_id == user.id, Favorite.dish_id == dish.id)):
        db.add(Favorite(user_id=user.id, dish_id=dish.id))
        db.commit()
    return list_favorites(db, user)


def remove_favorite(db: Session, user: User, dish_id: str) -> list[dict[str, Any]]:
    fav = db.scalar(select(Favorite).where(Favorite.user_id == user.id, Favorite.dish_id == dish_id.strip().upper()))
    if fav:
        db.delete(fav)
        db.commit()
    return list_favorites(db, user)


def usual_dishes(db: Session, user: User, limit: int = 3) -> list[dict[str, Any]]:
    """Preference memory: most frequently ordered dishes from this user's real order history."""
    rows = db.execute(
        select(OrderItem.dish_id, func.count(OrderItem.id).label("times"), func.max(Order.placed_at).label("last_at"), func.sum(OrderItem.quantity).label("qty"))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.user_id == user.id, Order.status != "CANCELLED")
        .group_by(OrderItem.dish_id)
        .order_by(func.count(OrderItem.id).desc(), func.max(Order.placed_at).desc())
        .limit(limit * 3)
    ).all()
    profile = safety_profile(user.profile)
    out: list[dict[str, Any]] = []
    for row in rows:
        dish = db.scalar(select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == row.dish_id))
        if not dish or not dish.restaurant or not dish.restaurant.is_open:
            continue
        verdict = inspect_dish(dish, profile)
        if not verdict.safe:
            continue
        out.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "price": money(dish.price),
                "times_ordered": int(row.times),
                "last_ordered_at": iso(row.last_at),
                "restaurant": {
                    "id": dish.restaurant.id,
                    "name": dish.restaurant.name,
                    "city": dish.restaurant.city,
                    "cuisine": dish.restaurant.cuisine,
                    "rating": dish.restaurant.rating,
                },
            }
        )
        if len(out) >= limit:
            break
    return out
