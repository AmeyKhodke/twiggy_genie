from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import CITY_CENTERS, EVAL_TOKEN_EXPIRE_MINUTES
from app.core.security import create_access_token
from app.models import Profile, User
from app.schemas.auth import EvalProfileRequest


def create_eval_user_and_token(db: Session, payload: EvalProfileRequest) -> str:
    city_center = CITY_CENTERS.get(payload.city)
    if not city_center:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported city '{payload.city}'. Supported: {', '.join(CITY_CENTERS.keys())}",
        )

    user = User(is_eval_user=True)
    db.add(user)
    db.flush()  # assigns user.id

    profile = Profile(
        user_id=user.id,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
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
