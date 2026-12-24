"""Pydantic request/response schemas."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    city: str | None = Field(default=None, max_length=60)
    diet: Diet | None = None
    allergens: list[str] = Field(default_factory=list, max_length=30)
    budget: float | None = Field(default=None, gt=0, le=100000)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one letter and one number")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    diet: Diet | None = None
    allergens: list[str] | None = Field(default=None, max_length=30)
    city: str | None = Field(default=None, max_length=60)
    budget: float | None = Field(default=None, gt=0, le=100000)
    clear_budget: bool = False
    spice_preference: int | None = Field(default=None, ge=0, le=5)
    favourite_cuisines: list[str] | None = Field(default=None, max_length=10)


class AddressCreateRequest(BaseModel):
    label: str = Field(default="Home", max_length=40)
    line1: str = Field(min_length=3, max_length=200)
    area: str = Field(default="", max_length=120)
    city: str = Field(min_length=2, max_length=60)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool = False


class AddressUpdateRequest(BaseModel):
    label: str | None = Field(default=None, max_length=40)
    line1: str | None = Field(default=None, min_length=3, max_length=200)
    area: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, min_length=2, max_length=60)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool | None = None


class CartItemAddRequest(BaseModel):
    dish_id: str = Field(min_length=2, max_length=10)
    quantity: int = Field(default=1, ge=0, le=50)
    mode: Literal["add", "set", "remove"] = "add"
    budget_cap: float | None = Field(default=None, gt=0, le=100000)
    clear_budget_cap: bool = False
    replace_existing: bool = False
    override_budget: bool = False


class CartItemUpdateRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class CartReplaceRequest(BaseModel):
    from_dish_id: str = Field(min_length=2, max_length=10)
    to_dish_id: str = Field(min_length=2, max_length=10)
    quantity: int | None = Field(default=None, ge=1, le=50)


class PreviewRequest(BaseModel):
    address_id: str | None = Field(default=None, max_length=36)
    delivery_instructions: str | None = Field(default=None, max_length=300)
    accept_budget_override: bool = False


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=8, max_length=64)
    acknowledge_high_value: bool = False
    acknowledge_budget_override: bool = False


class CancelOrderRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class EvalTokenRequest(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str = Field(min_length=2, max_length=60)
    budget: float | None = Field(default=None, gt=0, le=100000)


class ChatRequest(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=36)
    message: str = Field(min_length=1, max_length=2000)


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=160)


class FavoriteRequest(BaseModel):
    dish_id: str = Field(min_length=2, max_length=10)
