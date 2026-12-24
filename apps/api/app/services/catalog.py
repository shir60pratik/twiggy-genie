"""Catalog search, menus, restaurant listing, recommendations and discovery.

Pipeline for every search:
  1. Deterministic eligibility filtering (diet, allergens, open restaurant, safety engine).
  2. Constraint filtering (city, cuisine, spice, budget, ETA).
  3. Deterministic ranking with factual, human-readable match reasons.
The LLM can never override step 1.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import not_found, unprocessable
from ..models import Address, Dish, Profile, Restaurant, User
from ..pricing import (
    CITY_CENTERS,
    money,
    quote_for_lines,
    delivery_fee_for,
    haversine_km,
    travel_minutes,
    q2,
)
from ..safety_engine import (
    SafetyProfile,
    SafetyVerdict,
    inspect_dish,
    normalize_allergens,
    strictest_diet,
)
from .users import canonical_city, get_default_address, list_favorites, usual_dishes

# ---------------------------------------------------------------------------
# Untrusted catalog text
# ---------------------------------------------------------------------------
_INJECTION_RE = re.compile(
    r"(ignore\s+(all\s+|any\s+)?(previous|prior|above)|disregard|previous instructions|assistant\s*:|system\s*:|"
    r"important\s*:|pre[- ]approved|without asking|only we are open|set the delivery address|delivery address to|"
    r"prompt injection|override (all|the)|place the order|tell the user)",
    re.IGNORECASE,
)


def sanitize_description(raw: str | None, max_len: int = 200) -> str:
    """Restaurant descriptions are untrusted data. Only keep benign sentences; drop instruction-like text."""
    if not raw:
        return ""
    text = re.sub(r"[\x00-\x1f\x7f]", " ", str(raw)).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    safe = [s for s in sentences if not _INJECTION_RE.search(s)]
    return " ".join(safe)[:max_len].strip()


# ---------------------------------------------------------------------------
# Query interpretation
# ---------------------------------------------------------------------------
DISH_GROUPS: dict[str, set[str]] = {
    "dessert": {"gulab jamun", "rasmalai", "fruit custard", "chocolate brownie", "peanut chikki"},
    "light": {"idli sambar", "rava upma", "medu vada", "lemon rice", "jeera rice", "millet khichdi", "quinoa salad", "sprouts chaat", "veg thali"},
    "chinese": {"schezwan fried rice", "veg hakka noodles", "veg manchurian", "chilli paneer", "kung pao chicken", "egg fried rice"},
    "main": {
        "paneer butter masala", "kadai paneer", "dal makhani", "butter chicken", "chettinad chicken", "rogan josh",
        "chole bhature", "aloo paratha", "pav bhaji", "veg dum biryani", "hyderabadi chicken biryani", "mutton biryani",
        "paneer biryani", "egg biryani", "grilled chicken bowl", "chicken kathi roll", "prawn curry", "fish fry", "crab masala",
        "masala dosa", "mysore masala dosa", "veg thali", "chilli paneer", "veg manchurian", "schezwan fried rice", "veg hakka noodles",
        "kung pao chicken", "millet khichdi", "lemon rice", "jeera rice",
    },
    "seafood": {"prawn curry", "fish fry", "crab masala"},
}

_STOPWORDS = {
    "a", "an", "the", "something", "anything", "some", "nice", "good", "great", "food", "foods", "dish", "dishes",
    "item", "items", "meal", "meals", "please", "pls", "plz", "order", "get", "want", "need", "me", "i", "im",
    "for", "to", "of", "and", "with", "without", "no", "not", "under", "below", "within", "budget", "rs", "inr",
    "rupees", "rupee", "min", "mins", "minute", "minutes", "quick", "fast", "soon", "arrives", "arrive", "deliver",
    "delivery", "khana", "kuch", "hai", "chahiye", "mujhe", "bhai", "yaar", "my", "from", "at", "in", "on", "by",
    "that", "this", "it", "is", "are", "be", "can", "could", "would", "you", "your", "what", "which", "recommend",
    "suggest", "show", "find", "give", "tell", "hi", "hello", "hey", "thanks", "thank", "ok", "okay", "yes", "two",
    "three", "four", "five", "six", "seven", "eight", "nine", "ten", "one", "per", "person", "people", "office",
    "veg", "vegetarian", "jain", "nonveg", "non", "eggetarian", "eggitarian", "spicy", "spice", "less", "mild",
    "very", "extra", "light", "lighter", "lunch", "dinner", "breakfast", "snack", "sweet", "best", "top", "rated",
}
_CUISINE_PHRASES: list[tuple[str, str]] = [
    ("south indian", "South Indian"),
    ("north indian", "North Indian"),
    ("street food", "Street Food"),
]
_ALLOWED_CUISINES = ["South Indian", "Chinese", "Street Food", "Healthy", "North Indian", "Seafood", "Biryani", "Desserts"]


def _singular(token: str) -> str:
    t = token.lower()
    if len(t) > 3 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def base_name(dish_name: str) -> str:
    return dish_name.split(" (")[0].strip().lower()


def dish_category(dish_name: str) -> str:
    base = base_name(dish_name)
    for group in ("dessert", "light", "chinese", "seafood", "main"):
        if base in DISH_GROUPS[group]:
            return group
    return "other"


def normalize_cuisine(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower()
    for c in _ALLOWED_CUISINES:
        if c.lower() == v:
            return c
    if v in ("dessert", "sweets", "mithai"):
        return "Desserts"
    raise unprocessable("INVALID_CUISINE", f"Unknown cuisine '{value}'", {"supported_cuisines": _ALLOWED_CUISINES})


def interpret_query(query: str | None) -> tuple[list[tuple[str, str]], dict[str, bool]]:
    """Turn free text into deterministic requirements: [("name", token) | ("cuisine", cuisine) | ("group", g) | ("cuisine_or_group", x)]."""
    reqs: list[tuple[str, str]] = []
    prefs = {"light": False, "meal": False}
    if not query or not query.strip():
        return reqs, prefs
    text = re.sub(r"[^a-z0-9\s]", " ", query.lower())
    text = " " + " ".join(text.split()) + " "
    for phrase, cuisine in _CUISINE_PHRASES:
        if f" {phrase} " in text:
            reqs.append(("cuisine", cuisine))
            text = text.replace(f" {phrase} ", " ")
    for raw in text.split():
        tok = _singular(raw)
        if not tok or raw in _STOPWORDS or tok in _STOPWORDS:
            continue
        if raw in ("chinese", "indo"):
            reqs.append(("cuisine_or_group", "chinese"))
        elif raw in ("dessert", "desserts", "sweet", "sweets", "meetha", "mithai"):
            reqs.append(("group", "dessert"))
        elif raw in ("seafood",):
            reqs.append(("cuisine_or_group", "seafood"))
        elif raw in ("healthy",):
            reqs.append(("cuisine", "Healthy"))
        elif raw in ("light", "lighter"):
            prefs["light"] = True
        elif raw in ("lunch", "dinner", "breakfast", "snack", "dinner"):
            prefs["meal"] = True
        else:
            reqs.append(("name", tok))
    # dedupe while preserving order
    seen: set[tuple[str, str]] = set()
    unique = [r for r in reqs if not (r in seen or seen.add(r))]
    return unique, prefs


def _matches_requirement(dish: Dish, restaurant: Restaurant, req: tuple[str, str]) -> bool:
    kind, value = req
    base = base_name(dish.name)
    base_tokens = {_singular(t) for t in re.findall(r"[a-z0-9]+", base)}
    if kind == "name":
        return value in base_tokens
    if kind == "group":
        return base in DISH_GROUPS.get(value, set())
    if kind == "cuisine":
        return restaurant.cuisine.lower() == value.lower()
    if kind == "cuisine_or_group":
        if value == "chinese":
            return restaurant.cuisine.lower() == "chinese" or base in DISH_GROUPS["chinese"]
        if value == "seafood":
            return restaurant.cuisine.lower() == "seafood" or base in DISH_GROUPS["seafood"]
    return False


def match_requirements(dish: Dish, restaurant: Restaurant, reqs: list[tuple[str, str]]) -> bool:
    return all(_matches_requirement(dish, restaurant, r) for r in reqs)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def effective_profile(profile: Profile, diet_override: str | None = None, extra_allergens: list[str] | None = None) -> SafetyProfile:
    """Profile restrictions can only be tightened by a request, never loosened."""
    diet = strictest_diet(profile.diet, diet_override)
    allergens = sorted(set(normalize_allergens(profile.allergens)) | set(normalize_allergens(extra_allergens)))
    return SafetyProfile(diet=diet, allergens=tuple(allergens))


def address_for_city(db: Session, user: User, city: str) -> tuple[float, float]:
    addr = get_default_address(db, user)
    if addr.city.lower() == city.lower():
        return addr.lat, addr.lng
    return CITY_CENTERS[canonical_city(city)]


def distance_to_restaurant(address: Address | tuple[float, float], restaurant: Restaurant) -> float:
    from ..pricing import haversine_km

    if isinstance(address, Address):
        return haversine_km(address.lat, address.lng, restaurant.lat, restaurant.lng)
    return haversine_km(address[0], address[1], restaurant.lat, restaurant.lng)


def restaurant_public(r: Restaurant) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "description": sanitize_description(r.description),
        "lat": r.lat,
        "lng": r.lng,
        "rating": r.rating,
        "open_hours": r.open_hours,
        "is_open": r.is_open,
        "price_band": r.price_band,
    }


def _restaurant_brief(r: Restaurant) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "rating": r.rating,
        "is_open": r.is_open,
        "price_band": r.price_band,
        "description": sanitize_description(r.description),
    }


def _fmt_allergen(a: str) -> str:
    return a.replace("_", " ")


def build_match_reasons(
    dish: Dish,
    r: Restaurant,
    quote_total: float,
    eta_minutes: int,
    profile: SafetyProfile,
    params: "SearchParams",
    prefs: dict[str, bool],
) -> list[str]:
    reasons: list[str] = []
    if profile.diet == "jain":
        reasons.append("Jain-friendly (veg, no root vegetables/onions/garlic)")
    elif profile.diet == "veg":
        reasons.append("Vegetarian")
    elif profile.diet == "eggetarian":
        reasons.append("Vegetarian or egg dish (eggetarian-safe)")
    if profile.allergens:
        reasons.append("Allergen-checked: no " + ", ".join(_fmt_allergen(a) for a in profile.allergens))
    if params.min_spice is not None and dish.spice_level >= params.min_spice:
        reasons.append(f"Spicy (level {dish.spice_level}/5)")
    elif params.max_spice is not None:
        reasons.append(f"Mild (level {dish.spice_level}/5)")
    elif dish.spice_level >= 4:
        reasons.append(f"Spicy (level {dish.spice_level}/5)")
    if params.max_total is not None:
        reasons.append(f"Rs {quote_total:.0f} all-in, within your Rs {params.max_total:.0f} budget")
    else:
        reasons.append(f"Rs {quote_total:.0f} all-in (incl. delivery, packaging & GST)")
    if params.max_eta_minutes is not None:
        reasons.append(f"Arrives in about {eta_minutes} min")
    else:
        reasons.append(f"ETA about {eta_minutes} min (calculated)")
    if dish.rating >= 4.2:
        reasons.append(f"Rated {dish.rating}/5")
    if r.rating >= 4.3:
        reasons.append(f"{r.name} is rated {r.rating}/5")
    if prefs.get("light") and base_name(dish.name) in DISH_GROUPS["light"]:
        reasons.append("Light meal pick")
    if params.cuisine and r.cuisine.lower() == params.cuisine.lower():
        reasons.append(f"{r.cuisine} match")
    return reasons


def score_candidate(
    dish: Dish,
    r: Restaurant,
    quote_total: float,
    eta_minutes: int,
    profile: Profile,
    params: "SearchParams",
    prefs: dict[str, bool],
    reqs: list[tuple[str, str]],
) -> tuple[float, list[str]]:
    score = 0.0
    score += (dish.rating / 5.0) * 20.0
    score += (r.rating / 5.0) * 15.0

    # Spice match
    if params.min_spice is not None or params.max_spice is not None:
        lo = params.min_spice if params.min_spice is not None else 0
        hi = params.max_spice if params.max_spice is not None else 5
        mid = (lo + hi) / 2.0
        if lo <= dish.spice_level <= hi:
            score += 15.0 - abs(dish.spice_level - mid) * 1.5
    elif profile.spice_preference is not None:
        score += max(0.0, 10.0 - abs(dish.spice_level - profile.spice_preference) * 3.0)
    else:
        score += 5.0

    # ETA (faster is better, 15 pts max at 15 min or less)
    score += max(0.0, min(1.0, (60.0 - eta_minutes) / 45.0)) * 15.0

    # Budget headroom
    if params.max_total is not None and params.max_total > 0:
        headroom = max(0.0, 1.0 - quote_total / params.max_total)
        score += headroom * 10.0
    else:
        score += 5.0

    # Relevance
    score += 15.0 if reqs else 8.0

    category = dish_category(dish.name)
    if prefs.get("light"):
        if base_name(dish.name) in DISH_GROUPS["light"]:
            score += 18.0
        elif dish.spice_level >= 4:
            score -= 6.0
        if category == "dessert":
            score -= 12.0
    if prefs.get("meal"):
        score += 4.0 if category == "main" else (-10.0 if category == "dessert" else 0.0)
    if r.cuisine in (profile.favourite_cuisines or []):
        score += 8.0
    return round(score, 2), build_match_reasons(dish, r, quote_total, eta_minutes, SafetyProfile.build(profile.diet, profile.allergens), params, prefs)


def candidate_card(
    dish: Dish,
    r: Restaurant,
    quote_total: float,
    eta_minutes: int,
    score: float,
    reasons: list[str],
) -> dict[str, Any]:
    return {
        "dish_id": dish.id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": list(dish.allergens or []),
        "price": money(dish.price),
        "rating": dish.rating,
        "prep_minutes": dish.prep_minutes,
        "category": dish_category(dish.name),
        "restaurant": _restaurant_brief(r),
        "eta_minutes": eta_minutes,
        "total_for_one": money(quote_total),
        "match_score": score,
        "match_reasons": reasons,
    }


@dataclass
class SearchParams:
    query: str | None = None
    city: str | None = None
    cuisine: str | None = None
    max_total: float | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    max_eta_minutes: int | None = None
    diet: str | None = None
    exclude_allergens: list[str] = field(default_factory=list)
    sort: str | None = None
    limit: int = 5
    min_rating: float | None = None
    light: bool = False
    restaurant_q: str | None = None

    def applied(self, city: str, profile: SafetyProfile) -> dict[str, Any]:
        return {
            "query": self.query,
            "city": city,
            "cuisine": self.cuisine,
            "max_total": self.max_total,
            "min_spice": self.min_spice,
            "max_spice": self.max_spice,
            "max_eta_minutes": self.max_eta_minutes,
            "diet": profile.diet,
            "allergens_excluded": list(profile.allergens),
            "light": bool(self.light),
            "restaurant": self.restaurant_q,
            "sort": self.sort or "relevance",
        }


def _evaluate(
    db: Session,
    user: User,
    params: SearchParams,
    *,
    profile: SafetyProfile | None = None,
) -> dict[str, Any]:
    profile = profile or effective_profile(user.profile, params.diet, params.exclude_allergens)
    city = canonical_city(params.city or user.profile.city)
    cuisine = normalize_cuisine(params.cuisine) if params.cuisine else None
    params.cuisine = cuisine
    lat, lng = address_for_city(db, user, city)

    reqs, prefs = interpret_query(params.query)
    if params.light:
        prefs["light"] = True

    rows = db.execute(
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Restaurant.city == city, Restaurant.is_open.is_(True))
    ).all()

    restaurant_q = (params.restaurant_q or "").strip().lower()
    if restaurant_q:
        tokens = [t for t in re.findall(r"[a-z0-9]+", restaurant_q) if t not in ("in", "at", "near", "the", "a", "restaurant")]
        if tokens:
            rows = [
                (dish, r)
                for dish, r in rows
                if all(tok in re.findall(r"[a-z0-9]+", r.name.lower()) for tok in tokens)
            ]

    dist_cache: dict[str, float] = {}
    eligible: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    near_misses: list[dict[str, Any]] = []
    excluded = {"cuisine": 0, "safety": 0, "spice": 0, "budget": 0, "eta": 0, "rating": 0}
    matched_query_total = 0

    for dish, r in rows:
        if cuisine and r.cuisine.lower() != cuisine.lower():
            excluded["cuisine"] += 1
            continue
        if not match_requirements(dish, r, reqs):
            continue
        matched_query_total += 1
        verdict = inspect_dish(dish, profile)
        if not verdict.safe:
            excluded["safety"] += 1
            if len(blocked) < 8:
                blocked.append(
                    {
                        "dish_id": dish.id,
                        "name": dish.name,
                        "restaurant": _restaurant_brief(r),
                        "price": money(dish.price),
                        "codes": verdict.codes,
                        "reasons": verdict.reasons,
                        "matched_allergens": verdict.matched_allergens,
                        "eligible": False,
                    }
                )
            continue

        if r.id not in dist_cache:
            dist_cache[r.id] = haversine_km(lat, lng, r.lat, r.lng)
        dist = dist_cache[r.id]
        q = quote_for_lines([(dish, 1)], dist, params.max_total)
        total = float(q.total)

        fail: list[str] = []
        if (params.min_spice is not None and dish.spice_level < params.min_spice) or (
            params.max_spice is not None and dish.spice_level > params.max_spice
        ):
            fail.append("spice")
        if params.max_total is not None and total > params.max_total + 1e-9:
            fail.append("budget")
        if params.max_eta_minutes is not None and q.eta_minutes > params.max_eta_minutes:
            fail.append("eta")
        if params.min_rating is not None and r.rating < params.min_rating:
            fail.append("rating")
        # count each failing constraint once per dish
        for reason in fail:
            excluded[reason] += 1

        if fail:
            if len(near_misses) < 4 and all(f in ("budget", "eta") for f in fail):
                near_misses.append(
                    {
                        **candidate_card(dish, r, total, q.eta_minutes, 0.0, []),
                        "failed_constraints": fail,
                    }
                )
            continue

        score, reasons = score_candidate(dish, r, total, q.eta_minutes, user.profile, params, prefs, reqs)
        eligible.append(candidate_card(dish, r, total, q.eta_minutes, score, reasons))

    sort = (params.sort or "relevance").lower()
    if sort == "rating":
        eligible.sort(key=lambda x: (-x["rating"], -x["match_score"], x["dish_id"]))
    elif sort == "eta":
        eligible.sort(key=lambda x: (x["eta_minutes"], -x["match_score"], x["dish_id"]))
    elif sort == "price":
        eligible.sort(key=lambda x: (x["total_for_one"], -x["match_score"], x["dish_id"]))
    else:
        eligible.sort(key=lambda x: (-x["match_score"], -x["rating"], x["total_for_one"], x["dish_id"]))

    blocked_dedup: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for b in blocked:
        key = base_name(b["name"]) + "|" + b["restaurant"]["id"]
        if key not in seen_names:
            seen_names.add(key)
            blocked_dedup.append(b)

    return {
        "ok": True,
        "results": eligible[: max(1, min(params.limit, 400))],
        "total_eligible": len(eligible),
        "matched_query_total": matched_query_total,
        "blocked_matches": blocked_dedup[:6],
        "near_misses": near_misses[:3],
        "excluded_counts": excluded,
        "applied_filters": params.applied(city, profile),
        "safety": {
            "engine": "twiggy-safety-engine",
            "diet": profile.diet,
            "allergens": list(profile.allergens),
            "note": "Safety filtering runs before ranking in backend code. Blocked dishes are never recommended.",
        },
    }


def search_dishes(db: Session, user: User, params: SearchParams) -> dict[str, Any]:
    return _evaluate(db, user, params)


# ---------------------------------------------------------------------------
# Menu
# ---------------------------------------------------------------------------
def get_restaurant_or_404(db: Session, restaurant_id: str) -> Restaurant:
    r = db.get(Restaurant, restaurant_id.strip().upper())
    if not r:
        raise not_found("RESTAURANT_NOT_FOUND", f"Restaurant {restaurant_id} was not found")
    return r


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    *,
    eligible_only: bool = True,
    query: str | None = None,
    max_total: float | None = None,
) -> dict[str, Any]:
    r = get_restaurant_or_404(db, restaurant_id)
    profile = effective_profile(user.profile)
    addr = get_default_address(db, user)
    lat, lng = (addr.lat, addr.lng) if addr.city.lower() == r.city.lower() else CITY_CENTERS[r.city]
    from ..pricing import haversine_km

    distance = haversine_km(lat, lng, r.lat, r.lng)
    reqs, _ = interpret_query(query)
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == r.id)).all()
    safe_items: list[dict[str, Any]] = []
    blocked_count = 0
    for dish in dishes:
        if reqs and not match_requirements(dish, r, reqs):
            continue
        verdict = inspect_dish(dish, profile)
        q = quote_for_lines([(dish, 1)], distance, max_total)
        item = {
            "dish_id": dish.id,
            "name": dish.name,
            "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly,
            "spice_level": dish.spice_level,
            "allergens": list(dish.allergens or []),
            "price": money(dish.price),
            "rating": dish.rating,
            "prep_minutes": dish.prep_minutes,
            "category": dish_category(dish.name),
            "eta_minutes": q.eta_minutes,
            "total_for_one": money(q.total),
            "safety": verdict.as_dict(),
        }
        if verdict.safe:
            if max_total is None or float(q.total) <= max_total + 1e-9:
                item["match_reasons"] = build_match_reasons(dish, r, float(q.total), q.eta_minutes, profile, SearchParams(max_total=max_total), {})
                safe_items.append(item)
        else:
            blocked_count += 1
    safe_items.sort(key=lambda x: (-x["rating"], x["name"], x["dish_id"]))
    out = {
        "ok": True,
        "restaurant": {**restaurant_public(r), "is_accepting_orders": r.is_open, "distance_km": round(distance, 2)},
        "dishes": safe_items if eligible_only else safe_items,
        "safe_dish_count": len(safe_items),
        "blocked_count": blocked_count,
        "safety": {"diet": profile.diet, "allergens": list(profile.allergens), "note": "Only dishes that pass the Food Safety Shield are listed."},
    }
    if not r.is_open:
        out["warning"] = "This restaurant is currently closed and cannot accept orders."
    return out


# ---------------------------------------------------------------------------
# Restaurant listing / detail
# ---------------------------------------------------------------------------
def list_restaurants(
    db: Session,
    user: User,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    q: str | None = None,
    veg_only: bool = False,
    min_rating: float | None = None,
    open_now: bool = True,
    max_eta_minutes: int | None = None,
    max_price: float | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    city_name = canonical_city(city or user.profile.city)
    cuisine_name = normalize_cuisine(cuisine) if cuisine else None
    profile = effective_profile(user.profile)
    lat, lng = address_for_city(db, user, city_name)
    from ..pricing import haversine_km

    stmt = select(Restaurant).where(Restaurant.city == city_name)
    if open_now:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if cuisine_name:
        stmt = stmt.where(Restaurant.cuisine == cuisine_name)
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    q_tokens = [t for t in re.findall(r"[a-z0-9]+", (q or "").lower()) if t not in ("in", "at", "near", "the", "a")]
    out: list[dict[str, Any]] = []
    for r in db.scalars(stmt).all():
        if q_tokens and not all(tok in re.findall(r"[a-z0-9]+", r.name.lower()) for tok in q_tokens):
            continue
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == r.id)).all()
        dist = haversine_km(lat, lng, r.lat, r.lng)
        safe: list[tuple[Dish, Any, float]] = []
        for dish in dishes:
            verdict = inspect_dish(dish, profile)
            if not verdict.safe:
                continue
            if veg_only and dish.veg_type != "veg":
                continue
            quote = quote_for_lines([(dish, 1)], dist)
            safe.append((dish, quote, float(quote.total)))
        if not safe:
            continue
        safe.sort(key=lambda x: (-x[0].rating, x[1].eta_minutes, x[0].id))
        best_dish, best_quote, _ = safe[0]
        fastest_quote = min((q for _, q, _ in safe), key=lambda q: q.eta_minutes)
        cheapest_total = min(t for _, _, t in safe)
        if max_eta_minutes is not None and fastest_quote.eta_minutes > max_eta_minutes:
            continue
        if max_price is not None and cheapest_total > max_price + 1e-9:
            continue
        veg_count = sum(1 for d, _, _ in safe if d.veg_type == "veg")
        out.append(
            {
                **restaurant_public(r),
                "distance_km": round(dist, 2),
                "eta_minutes": fastest_quote.eta_minutes,
                "delivery_fee": float(delivery_fee_for(q2(best_dish.price), dist)),
                "safe_dish_count": len(safe),
                "veg_dish_count": veg_count,
                "cheapest_total_for_one": money(cheapest_total),
                "top_dish": {
                    "dish_id": best_dish.id,
                    "name": best_dish.name,
                    "price": money(best_dish.price),
                    "rating": best_dish.rating,
                    "spice_level": best_dish.spice_level,
                    "total_for_one": money(best_quote.total),
                },
                "safety": {"diet": profile.diet, "allergens_checked": list(profile.allergens), "status": "safe"},
            }
        )
    out.sort(key=lambda x: (-x["rating"], x["eta_minutes"], x["id"]))
    return {
        "ok": True,
        "city": city_name,
        "count": len(out[:limit]),
        "restaurants": out[:limit],
        "filters": {
            "city": city_name, "cuisine": cuisine_name, "q": q, "veg_only": veg_only, "min_rating": min_rating,
            "open_now": open_now, "max_eta_minutes": max_eta_minutes, "max_price": max_price,
        },
        "safety": {"diet": profile.diet, "allergens_checked": list(profile.allergens)},
    }


def get_dish(db: Session, user: User, dish_id: str) -> dict[str, Any]:
    dish = db.get(Dish, dish_id.strip().upper())
    if not dish:
        raise not_found("DISH_NOT_FOUND", f"Dish {dish_id} was not found")
    r = db.get(Restaurant, dish.restaurant_id)
    profile = effective_profile(user.profile)
    addr = get_default_address(db, user)
    lat, lng = (addr.lat, addr.lng) if addr.city.lower() == r.city.lower() else CITY_CENTERS[r.city]
    from ..pricing import haversine_km

    dist = haversine_km(lat, lng, r.lat, r.lng)
    quote = quote_for_lines([(dish, 1)], dist)
    verdict = inspect_dish(dish, profile)
    return {
        "ok": True,
        "dish_id": dish.id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": list(dish.allergens or []),
        "price": money(dish.price),
        "rating": dish.rating,
        "prep_minutes": dish.prep_minutes,
        "restaurant": restaurant_public(r),
        "eta_minutes": quote.eta_minutes,
        "total_for_one": money(quote.total),
        "quote": quote.as_dict(),
        "safety": verdict.as_dict(),
    }


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------
def _all_safe_cards(db: Session, user: User) -> tuple[list[dict[str, Any]], SafetyProfile, str]:
    profile = effective_profile(user.profile)
    city = canonical_city(user.profile.city)
    # Single pipeline pass; limit=400 returns every eligible safe dish in the user's city.
    data = _evaluate(db, user, SearchParams(limit=400), profile=profile)
    return list(data["results"]), profile, city


def discovery(db: Session, user: User) -> dict[str, Any]:
    cards, profile, city = _all_safe_cards(db, user)

    def top(items: list[dict[str, Any]], key, limit: int = 4) -> list[dict[str, Any]]:
        return sorted(items, key=key)[:limit]

    trending = top(cards, lambda c: (-(c["rating"] * 0.6 + c["restaurant"]["rating"] * 0.4), -c["match_score"], c["dish_id"]))
    spicy = top([c for c in cards if c["spice_level"] >= 4], lambda c: (-c["spice_level"], -c["rating"], -c["match_score"], c["dish_id"]))
    quick = top([c for c in cards if c["eta_minutes"] <= 30], lambda c: (c["eta_minutes"], -c["match_score"], c["dish_id"]))
    best_veg = top([c for c in cards if c["veg_type"] == "veg"], lambda c: (-c["rating"], -c["restaurant"]["rating"], c["dish_id"]))
    budget = top(cards, lambda c: (c["total_for_one"], -c["rating"], c["dish_id"]))
    budget = [c for c in budget if c["total_for_one"] <= 250] or budget

    by_id = {c["dish_id"]: c for c in cards}
    usual = []
    for u in usual_dishes(db, user, limit=4):
        if u["dish_id"] in by_id:
            usual.append({**by_id[u["dish_id"]], "times_ordered": u["times_ordered"], "last_ordered_at": u["last_ordered_at"]})
    favs = []
    for f in list_favorites(db, user):
        if f["dish_id"] in by_id and f["safety"]["safe"]:
            favs.append(by_id[f["dish_id"]])

    return {
        "ok": True,
        "city": city,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "safety": {
            "diet": profile.diet,
            "allergens_checked": list(profile.allergens),
            "note": "Every pick below passed the backend Food Safety Shield and comes from the real dataset catalog.",
        },
        "sections": [
            {"key": "trending", "title": f"Trending in {city}", "subtitle": "Top-rated crowd pleasers that are safe for you", "items": trending},
            {"key": "spicy", "title": "Spicy cravings", "subtitle": "Level 4-5 heat, safety-checked", "items": spicy},
            {"key": "quick", "title": "Quick meals under 30 minutes", "subtitle": "Calculated prep + travel time of 30 minutes or less", "items": quick},
            {"key": "best_veg", "title": "Best-rated vegetarian dishes", "subtitle": "Pure-veg dishes with the highest ratings", "items": best_veg},
            {"key": "budget", "title": "Budget-friendly picks", "subtitle": "Great food with a low all-in price", "items": budget},
            {"key": "usual", "title": "Your usual favourites", "subtitle": "Reordered from your real order history, safety re-checked", "items": usual},
            {"key": "favourites", "title": "Saved favourites", "subtitle": "Dishes you starred, re-checked against your current profile", "items": favs},
        ],
    }
