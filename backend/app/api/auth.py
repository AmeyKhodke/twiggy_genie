"""M1 auth & profile endpoints: signup, login, editable profile/address."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database import get_db
from app.models import User
from app.schemas.auth import (
    LoginRequest,
    ProfileResponse,
    SignupRequest,
    TokenResponse,
    UpdateProfileRequest,
)
from app.services import auth_service

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/signup", response_model=TokenResponse)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> TokenResponse:
    return TokenResponse(token=auth_service.signup_user_and_token(db, payload))


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    return TokenResponse(token=auth_service.login_user_and_token(db, payload))


@router.patch("/me", response_model=ProfileResponse)
@router.put("/me", response_model=ProfileResponse)
def update_me(
    payload: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return auth_service.update_profile(db, current_user, payload)
