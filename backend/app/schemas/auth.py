from typing import Literal

from pydantic import BaseModel, Field


Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


class EvalProfileRequest(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1)
    budget: float = 500


class TokenResponse(BaseModel):
    token: str


class ProfileResponse(BaseModel):
    user_id: str
    diet: str
    allergens: list[str]
    city: str
    default_budget: float | None
    lat: float | None
    lng: float | None
    is_eval_user: bool
