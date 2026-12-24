"""Profile, addresses, favourites and preference memory."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..audit import audit
from ..database import get_db
from ..models import User
from ..schemas import AddressCreateRequest, AddressUpdateRequest, FavoriteRequest, ProfileUpdateRequest
from ..security import client_ip, get_current_user
from ..services.users import (
    add_address,
    add_favorite,
    address_public,
    delete_address,
    list_favorites,
    refresh_user,
    remove_favorite,
    update_address,
    update_profile,
    user_public,
    usual_dishes,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_public(refresh_user(db, user))


@router.patch("/me")
def patch_me(payload: ProfileUpdateRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = payload.model_dump(exclude_unset=True)
    updated = update_profile(db, user, data)
    audit(db, "profile.updated", user_id=user.id, details={"fields": sorted(data.keys())}, ip=client_ip(request), commit=True)
    return user_public(updated)


@router.get("/me/favorites")
def get_favorites(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"favorites": list_favorites(db, user)}


@router.post("/me/favorites")
def post_favorite(payload: FavoriteRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"favorites": add_favorite(db, user, payload.dish_id)}


@router.delete("/me/favorites/{dish_id}")
def delete_favorite(dish_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"favorites": remove_favorite(db, user, dish_id)}


@router.get("/me/usual")
def get_usual(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"usual": usual_dishes(db, user)}


@router.post("/me/addresses", status_code=201)
def post_address(payload: AddressCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    addr = add_address(db, user, payload.model_dump())
    return address_public(addr)


@router.patch("/me/addresses/{address_id}")
def patch_address(address_id: str, payload: AddressUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    addr = update_address(db, user, address_id, payload.model_dump(exclude_unset=True))
    return address_public(addr)


@router.delete("/me/addresses/{address_id}")
def remove_address(address_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    delete_address(db, user, address_id)
    return {"ok": True}
