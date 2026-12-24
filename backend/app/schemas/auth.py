from typing import Literal

from pydantic import BaseModel, Field


Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


class EvalProfileRequest(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1)
    budget: float = 500


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1)
    address_text: str = Field(min_length=3, max_length=500)
    default_budget: float = Field(default=500, gt=0, le=100000)
    lat: float | None = None
    lng: float | None = None


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1)


class UpdateProfileRequest(BaseModel):
    diet: Diet | None = None
    allergens: list[str] | None = None
    city: str | None = None
    address_text: str | None = Field(default=None, min_length=3, max_length=500)
    default_budget: float | None = Field(default=None, gt=0, le=100000)
    lat: float | None = None
    lng: float | None = None


class TokenResponse(BaseModel):
    token: str


class ProfileResponse(BaseModel):
    user_id: str
    email: str | None = None
    diet: str
    allergens: list[str]
    city: str
    address_text: str | None = None
    default_budget: float | None
    lat: float | None
    lng: float | None
    is_eval_user: bool
