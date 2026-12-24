"""Authentication: register, login, current user."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..audit import audit
from ..database import get_db
from ..errors import unauthorized
from ..models import User
from ..schemas import LoginRequest, RegisterRequest
from ..security import client_ip, create_access_token, get_current_user, hash_password, verify_password
from ..services.users import create_user, find_user_by_email, refresh_user, user_public

router = APIRouter(prefix="/auth", tags=["auth"])

_DUMMY_HASH = hash_password("not-a-real-password-123")


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    user = create_user(
        db,
        name=payload.name,
        email=str(payload.email),
        password=payload.password,
        city=payload.city,
        diet=payload.diet,
        allergens=payload.allergens,
        budget=payload.budget,
    )
    audit(db, "auth.register", user_id=user.id, ip=client_ip(request), commit=True)
    user = refresh_user(db, user)
    return {"token": create_access_token(user.id), "token_type": "bearer", "user": user_public(user)}


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = find_user_by_email(db, str(payload.email))
    if not user or not verify_password(payload.password, user.password_hash):
        if not user:
            verify_password(payload.password, _DUMMY_HASH)  # reduce timing difference
        audit(db, "auth.login_failed", ip=client_ip(request), details={"email_domain": str(payload.email).split("@")[-1]}, commit=True)
        raise unauthorized("Incorrect email or password", code="INVALID_CREDENTIALS")
    audit(db, "auth.login", user_id=user.id, ip=client_ip(request), commit=True)
    return {"token": create_access_token(user.id), "token_type": "bearer", "user": user_public(refresh_user(db, user))}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_public(refresh_user(db, user))
