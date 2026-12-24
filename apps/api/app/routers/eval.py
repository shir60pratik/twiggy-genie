"""Evaluation-only endpoint: creates a fresh isolated user and returns a bearer token.

POST /api/eval/token  ->  {"token": "<jwt>"}
The token is a normal access token: it works for the REST API and as the MCP bearer token.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..audit import audit
from ..database import get_db
from ..schemas import EvalTokenRequest
from ..security import client_ip, create_access_token
from ..services.users import create_eval_user

router = APIRouter(prefix="/eval", tags=["evaluation"])


class EvalTokenResponse(BaseModel):
    token: str


@router.post("/token", response_model=EvalTokenResponse)
def create_eval_token(payload: EvalTokenRequest, request: Request, db: Session = Depends(get_db)):
    user = create_eval_user(db, diet=payload.diet, allergens=payload.allergens, city=payload.city, budget=payload.budget)
    audit(db, "eval.token.created", user_id=user.id, details={"diet": payload.diet, "city": payload.city, "budget": payload.budget}, ip=client_ip(request), commit=True)
    return EvalTokenResponse(token=create_access_token(user.id))
