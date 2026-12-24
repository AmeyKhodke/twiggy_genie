"""G2 preference memory REST endpoints (user-scoped, bearer-auth protected)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database import get_db
from app.models import User
from app.services import preferences as pref_service

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


class SetPreferenceRequest(BaseModel):
    key: str
    value: Any


class SetPreferenceResponse(BaseModel):
    key: str
    value: Any
    source: str
    confidence: float
    updated_at: Any


class PreferencesResponse(BaseModel):
    preferences: list[dict[str, Any]]


@router.get("", response_model=PreferencesResponse)
def list_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PreferencesResponse:
    return PreferencesResponse(preferences=pref_service.get_preferences(db, current_user))


@router.post("", response_model=SetPreferenceResponse)
def upsert_preference(
    payload: SetPreferenceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SetPreferenceResponse:
    return SetPreferenceResponse(**pref_service.set_preference(
        db, current_user, payload.key, payload.value, source="explicit"
    ))


@router.delete("/{key}")
def remove_preference(
    key: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return pref_service.delete_preference(db, current_user, key)
