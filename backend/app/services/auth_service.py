"""Auth & profile service: eval tokens + real signup/login/editable profile."""
from __future__ import annotations

import bcrypt
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import CITY_CENTERS, EVAL_TOKEN_EXPIRE_MINUTES
from app.core.security import create_access_token
from app.models import Profile, User
from app.schemas.auth import (
    EvalProfileRequest,
    LoginRequest,
    ProfileResponse,
    SignupRequest,
    UpdateProfileRequest,
)


def _hash_password(password: str) -> str:
    raw = password.encode("utf-8")
    if len(raw) > 72:
        raise HTTPException(status_code=400, detail="Password must be at most 72 bytes")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def _normalize_email(email: str) -> str:
    clean = email.strip().lower()
    if "@" not in clean or "." not in clean.split("@")[-1] or clean.startswith("@") or clean.endswith("@"):
        raise HTTPException(status_code=400, detail="Invalid email address")
    return clean


def _normalize_allergens(allergens: list[str]) -> list[str]:
    return sorted({a.strip().lower() for a in allergens if a and a.strip()})


def _city_center(city: str) -> dict[str, float]:
    center = CITY_CENTERS.get(city)
    if not center:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported city '{city}'. Supported: {', '.join(CITY_CENTERS.keys())}",
        )
    return center


def profile_response(user: User, profile: Profile) -> ProfileResponse:
    return ProfileResponse(
        user_id=str(user.id),
        email=user.email,
        diet=profile.diet,
        allergens=profile.allergens or [],
        city=profile.city,
        address_text=profile.address_text,
        default_budget=profile.default_budget,
        lat=profile.lat,
        lng=profile.lng,
        is_eval_user=user.is_eval_user,
    )


def create_eval_user_and_token(db: Session, payload: EvalProfileRequest) -> str:
    city_center = _city_center(payload.city)

    user = User(is_eval_user=True)
    db.add(user)
    db.flush()  # assigns user.id

    profile = Profile(
        user_id=user.id,
        diet=payload.diet,
        allergens=_normalize_allergens(payload.allergens),
        city=payload.city,
        address_text=None,
        lat=city_center["lat"],
        lng=city_center["lng"],
        default_budget=payload.budget,
    )
    db.add(profile)
    db.commit()
    db.refresh(user)

    return create_access_token(
        user_id=user.id,
        is_eval_user=True,
        expires_minutes=EVAL_TOKEN_EXPIRE_MINUTES,
    )


def signup_user_and_token(db: Session, payload: SignupRequest) -> str:
    """Create a real user with hashed password + editable profile; return bearer token."""
    email = _normalize_email(payload.email)
    city_center = _city_center(payload.city)
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    password_hash = _hash_password(payload.password)

    user = User(email=email, password_hash=password_hash, is_eval_user=False)
    db.add(user)
    db.flush()

    profile = Profile(
        user_id=user.id,
        diet=payload.diet,
        allergens=_normalize_allergens(payload.allergens),
        city=payload.city,
        address_text=payload.address_text.strip(),
        lat=payload.lat if payload.lat is not None else city_center["lat"],
        lng=payload.lng if payload.lng is not None else city_center["lng"],
        default_budget=payload.default_budget,
    )
    db.add(profile)
    db.commit()
    db.refresh(user)

    return create_access_token(user_id=user.id, is_eval_user=False)


def login_user_and_token(db: Session, payload: LoginRequest) -> str:
    email = _normalize_email(payload.email)
    user = db.scalar(select(User).where(User.email == email))
    if not user or not user.password_hash or not _verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return create_access_token(user_id=user.id, is_eval_user=bool(user.is_eval_user))


def update_profile(db: Session, user: User, payload: UpdateProfileRequest) -> ProfileResponse:
    """Patch profile/address/diet/allergens/budget; returns updated profile."""
    profile = db.get(Profile, user.id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    data = payload.model_dump(exclude_unset=True)
    if "city" in data and data["city"] is not None:
        center = _city_center(data["city"])
        profile.city = data["city"]
        # Unless coordinates are explicitly supplied, move with the city.
        if "lat" not in data and "lng" not in data:
            profile.lat = center["lat"]
            profile.lng = center["lng"]
    if "diet" in data and data["diet"] is not None:
        profile.diet = data["diet"]
    if "allergens" in data and data["allergens"] is not None:
        profile.allergens = _normalize_allergens(data["allergens"])
    if "address_text" in data and data["address_text"] is not None:
        profile.address_text = data["address_text"].strip()
    if "default_budget" in data and data["default_budget"] is not None:
        profile.default_budget = data["default_budget"]
    if "lat" in data and data["lat"] is not None:
        profile.lat = data["lat"]
    if "lng" in data and data["lng"] is not None:
        profile.lng = data["lng"]

    db.commit()
    db.refresh(profile)
    return profile_response(user, profile)
