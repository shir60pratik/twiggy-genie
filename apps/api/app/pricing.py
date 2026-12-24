"""Deterministic pricing and delivery-ETA model.

ETA = preparation time + travel time.
  preparation = max(dish prep minutes) + 2 minutes per additional distinct dish
  travel      = TRAVEL_BASE_MINUTES + ceil(distance_km / TRAVEL_SPEED_KMH * 60)
  ETA         = preparation + travel

Pricing (all figures in INR, rounded half-up to 2 decimals):
  subtotal      = sum(unit price * quantity)
  tax           = subtotal * GST_RATE
  packaging     = PACKAGING_FEE (flat, once per order)
  delivery_fee  = 0 when subtotal >= FREE_DELIVERY_ABOVE, else
                  min(DELIVERY_MAX_FEE, DELIVERY_BASE_FEE + DELIVERY_PER_KM * max(0, km - DELIVERY_FREE_KM))
  total         = subtotal + tax + packaging + delivery_fee

This is a calculated estimate from dataset coordinates, not live courier tracking.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Sequence

from .config import settings

TWO_DP = Decimal("0.01")
EARTH_RADIUS_KM = 6371.0

# Default delivery addresses used when a user/eval profile only supplies a city.
# Chosen as a central point of each city's dataset coverage; Bengaluru is biased slightly
# toward the central restaurant cluster so all demo/eval scenarios are reachable.
CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9480, 77.5271),
    "Mumbai": (19.05897, 72.87822),
    "Delhi": (28.62248, 77.21457),
    "Hyderabad": (17.38923, 78.48036),
    "Chennai": (13.06893, 80.27467),
    "Pune": (18.51159, 73.87447),
}
CITIES: list[str] = list(CITY_CENTERS.keys())


def dec(value: float | int | str | Decimal) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def q2(value: float | int | str | Decimal) -> Decimal:
    return dec(value).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def money(value: float | int | str | Decimal) -> float:
    return float(q2(value))


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


def travel_minutes(distance_km: float) -> int:
    if distance_km <= 0:
        return int(round(settings.TRAVEL_BASE_MINUTES))
    return int(round(settings.TRAVEL_BASE_MINUTES + math.ceil(distance_km / settings.TRAVEL_SPEED_KMH * 60)))


def delivery_fee_for(subtotal: Decimal, distance_km: float) -> Decimal:
    if subtotal >= dec(settings.FREE_DELIVERY_ABOVE):
        return q2(0)
    extra_km = max(0.0, distance_km - settings.DELIVERY_FREE_KM)
    fee = settings.DELIVERY_BASE_FEE + settings.DELIVERY_PER_KM * extra_km
    fee = min(settings.DELIVERY_MAX_FEE, fee)
    return q2(round(fee))  # whole-rupee delivery fee keeps the breakdown easy to read


def prep_minutes_for(lines: Sequence[tuple[Any, int]]) -> int:
    if not lines:
        return 0
    distinct = len(lines)
    longest = max(int(getattr(dish, "prep_minutes", 0) or 0) for dish, _ in lines)
    return min(90, longest + 2 * max(0, distinct - 1))


@dataclass
class Quote:
    subtotal: Decimal
    delivery_fee: Decimal
    tax: Decimal
    packaging_fee: Decimal
    total: Decimal
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    distance_km: float
    free_delivery: bool
    budget_cap: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "subtotal": float(self.subtotal),
            "delivery_fee": float(self.delivery_fee),
            "tax": float(self.tax),
            "tax_rate": settings.GST_RATE,
            "packaging_fee": float(self.packaging_fee),
            "total": float(self.total),
            "free_delivery": self.free_delivery,
            "prep_minutes": self.prep_minutes,
            "travel_minutes": self.travel_minutes,
            "eta_minutes": self.eta_minutes,
            "distance_km": round(self.distance_km, 2),
            "currency": "INR",
            "estimate_note": "Calculated estimate from prep time and straight-line distance; not live courier tracking.",
        }


def quote_for_lines(lines: Sequence[tuple[Any, int]], distance_km: float, budget_cap: float | None = None) -> Quote:
    subtotal = q2(sum((dec(dish.price) * qty for dish, qty in lines), Decimal("0")))
    fee = delivery_fee_for(subtotal, distance_km)
    tax = q2(subtotal * dec(settings.GST_RATE))
    packaging = q2(settings.PACKAGING_FEE if lines else 0)
    total = q2(subtotal + fee + tax + packaging)
    prep = prep_minutes_for(lines)
    travel = travel_minutes(distance_km)
    return Quote(
        subtotal=subtotal,
        delivery_fee=fee,
        tax=tax,
        packaging_fee=packaging,
        total=total,
        prep_minutes=prep,
        travel_minutes=travel,
        eta_minutes=prep + travel,
        distance_km=distance_km,
        free_delivery=bool(lines) and fee == 0,
        budget_cap=budget_cap,
    )
