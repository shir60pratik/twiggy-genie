"""Restaurants, menus, dish search and discovery."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..errors import not_found
from ..models import Restaurant, User
from ..security import get_current_user
from ..services import catalog as cat
from ..services.catalog import SearchParams

router = APIRouter(tags=["catalog"])


@router.get("/restaurants")
def restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    q: str | None = Query(default=None, max_length=80),
    veg_only: bool = False,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    open_now: bool = True,
    max_eta_minutes: int | None = Query(default=None, ge=1, le=240),
    max_price: float | None = Query(default=None, gt=0, le=100000),
    limit: int = Query(default=30, ge=1, le=60),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return cat.list_restaurants(
        db, user, city=city, cuisine=cuisine, q=q, veg_only=veg_only, min_rating=min_rating,
        open_now=open_now, max_eta_minutes=max_eta_minutes, max_price=max_price, limit=limit,
    )


@router.get("/restaurants/{restaurant_id}")
def restaurant_detail(restaurant_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = db.get(Restaurant, restaurant_id.strip().upper())
    if not r:
        raise not_found("RESTAURANT_NOT_FOUND", f"Restaurant {restaurant_id} was not found")
    menu = cat.get_menu(db, user, r.id, eligible_only=True)
    return {
        "ok": True,
        "restaurant": cat.restaurant_public(r),
        "safe_dish_count": menu["safe_dish_count"],
        "blocked_count": menu["blocked_count"],
    }


@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(
    restaurant_id: str,
    eligible_only: bool = True,
    q: str | None = Query(default=None, max_length=120),
    max_total: float | None = Query(default=None, gt=0, le=100000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return cat.get_menu(db, user, restaurant_id, eligible_only=eligible_only, query=q, max_total=max_total)


@router.get("/dishes/search")
def dishes_search(
    q: str | None = Query(default=None, max_length=160),
    city: str | None = None,
    cuisine: str | None = None,
    max_total: float | None = Query(default=None, gt=0, le=100000),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1, le=240),
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None,
    exclude_allergens: list[str] = Query(default=[]),
    sort: Literal["relevance", "rating", "eta", "price"] | None = None,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    restaurant: str | None = Query(default=None, max_length=80),
    light: bool = False,
    limit: int = Query(default=5, ge=1, le=12),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    flat_allergens: list[str] = []
    for entry in exclude_allergens:
        flat_allergens.extend(a.strip() for a in entry.split(",") if a.strip())
    params = SearchParams(
        query=q, city=city, cuisine=cuisine, max_total=max_total, min_spice=min_spice, max_spice=max_spice,
        max_eta_minutes=max_eta_minutes, diet=diet, exclude_allergens=flat_allergens, sort=sort, limit=limit,
        min_rating=min_rating, light=light, restaurant_q=restaurant,
    )
    return cat.search_dishes(db, user, params)


@router.get("/dishes/{dish_id}")
def dish_detail(dish_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cat.get_dish(db, user, dish_id)


@router.get("/discovery")
def get_discovery(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cat.discovery(db, user)
