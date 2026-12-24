"""Live cart endpoints. Every response returns the complete cart view so the UI can re-render immediately."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import CartItemAddRequest, CartItemUpdateRequest, CartReplaceRequest
from ..security import client_ip, get_current_user
from ..services import cart as cart_service

router = APIRouter(prefix="/cart", tags=["cart"])


@router.get("")
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cart = cart_service.get_or_create_cart(db, user)
    return cart_service.build_cart_view(db, user, cart)


@router.post("/items")
def add_item(payload: CartItemAddRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.add_to_cart(
        db, user, payload.dish_id, quantity=payload.quantity, mode=payload.mode, budget_cap=payload.budget_cap,
        clear_budget_cap=payload.clear_budget_cap, replace_existing=payload.replace_existing,
        override_budget=payload.override_budget, ip=client_ip(request),
    )


@router.patch("/items/{dish_id}")
def update_item(dish_id: str, payload: CartItemUpdateRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.set_cart_quantity(db, user, dish_id, payload.quantity, ip=client_ip(request))


@router.delete("/items/{dish_id}")
def delete_item(dish_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.remove_cart_item(db, user, dish_id, ip=client_ip(request))


@router.delete("")
def clear(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.clear_cart(db, user, ip=client_ip(request))


@router.post("/replace")
def replace_item(payload: CartReplaceRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.replace_cart_item(db, user, payload.from_dish_id, payload.to_dish_id, payload.quantity, ip=client_ip(request))
