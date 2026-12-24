"""G2 Preference memory service.

Preferences are user-scoped, durable across turns/sessions, and advisory only.
Safety fields (diet, allergens, city) remain authoritative in `profiles` and
cannot be modified through preference memory.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Order, OrderItem, Restaurant, User, UserPreference, utcnow

CUISINES = {
    "North Indian", "South Indian", "Biryani", "Chinese",
    "Seafood", "Desserts", "Street Food", "Healthy",
}
SPICE_LEVELS = {"mild", "medium", "spicy"}

# key -> validator; returns normalized JSON-serializable value or raises HTTP 400.
PREFERENCE_VALIDATORS: dict[str, Any] = {}


def _validate_cuisine(value: Any) -> str:
    if not isinstance(value, str) or value not in CUISINES:
        raise HTTPException(status_code=400, detail=f"favorite_cuisine must be one of: {sorted(CUISINES)}")
    return value


def _validate_spice(value: Any) -> str:
    if not isinstance(value, str) or value.lower() not in SPICE_LEVELS:
        raise HTTPException(status_code=400, detail="spice_preference must be mild, medium or spicy")
    return value.lower()


def _validate_positive_number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) <= 0:
        raise HTTPException(status_code=400, detail="Value must be a positive number")
    return round(float(value), 2)


def _validate_positive_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise HTTPException(status_code=400, detail="Value must be a positive integer")
    return value


def _validate_dish_id(value: Any) -> str:
    if not isinstance(value, str) or not value.startswith("D") or not value[1:].isdigit():
        raise HTTPException(status_code=400, detail="favorite_dish must be a dish ID like D0001")
    return value


def _validate_restaurant_id(value: Any) -> str:
    if not isinstance(value, str) or not value.startswith("R") or not value[1:].isdigit():
        raise HTTPException(status_code=400, detail="favorite_restaurant must be a restaurant ID like R001")
    return value


def _validate_ingredients(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise HTTPException(status_code=400, detail="disliked_ingredients must be a list of non-empty strings")
    return sorted({v.strip().lower() for v in value})


PREFERENCE_VALIDATORS = {
    "favorite_cuisine": _validate_cuisine,
    "spice_preference": _validate_spice,
    "preferred_budget": _validate_positive_number,
    "max_eta_minutes": _validate_positive_int,
    "favorite_restaurant": _validate_restaurant_id,
    "favorite_dish": _validate_dish_id,
    "disliked_ingredients": _validate_ingredients,
}

PROTECTED_KEYS = {"diet", "allergens", "city", "address", "lat", "lng"}


def _pref_out(p: UserPreference) -> dict[str, Any]:
    return {
        "key": p.key,
        "value": p.value,
        "source": p.source,
        "confidence": float(p.confidence),
        "updated_at": p.updated_at,
    }


def get_preferences(db: Session, user: User) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(UserPreference)
        .where(UserPreference.user_id == user.id)
        .order_by(UserPreference.key.asc())
    ).all()
    return [_pref_out(p) for p in rows]


def set_preference(
    db: Session,
    user: User,
    key: str,
    value: Any,
    *,
    source: str = "explicit",
    confidence: float = 1.0,
) -> dict[str, Any]:
    if key in PROTECTED_KEYS:
        raise HTTPException(
            status_code=400,
            detail=f"'{key}' is a safety/profile field and cannot be changed via preference memory",
        )
    validator = PREFERENCE_VALIDATORS.get(key)
    if validator is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown preference key '{key}'. Allowed: {sorted(PREFERENCE_VALIDATORS)}",
        )
    normalized = validator(value)
    if source not in {"explicit", "inferred_order"}:
        raise HTTPException(status_code=400, detail="Invalid preference source")

    pref = db.scalar(
        select(UserPreference).where(UserPreference.user_id == user.id, UserPreference.key == key)
    )
    # Explicit user statements always outrank inferred order habits.
    if pref and pref.source == "explicit" and source == "inferred_order":
        return _pref_out(pref)

    if pref is None:
        pref = UserPreference(user_id=user.id, key=key, value=normalized, source=source, confidence=confidence)
        db.add(pref)
    else:
        pref.value = normalized
        pref.source = source
        pref.confidence = confidence
        pref.updated_at = utcnow()
    db.commit()
    db.refresh(pref)
    return _pref_out(pref)


def delete_preference(db: Session, user: User, key: str) -> dict[str, Any]:
    pref = db.scalar(
        select(UserPreference).where(UserPreference.user_id == user.id, UserPreference.key == key)
    )
    if pref is None:
        raise HTTPException(status_code=404, detail="Preference not found")
    db.delete(pref)
    db.commit()
    return {"status": "ok", "deleted": key}


def learn_from_order(db: Session, user: User, order: Order) -> list[dict[str, Any]]:
    """Best-effort inference of taste preferences from a successfully placed order."""
    try:
        restaurant = db.get(Restaurant, order.restaurant_id)
        if restaurant:
            set_preference(db, user, "favorite_cuisine", restaurant.cuisine,
                           source="inferred_order", confidence=0.6)
            set_preference(db, user, "favorite_restaurant", restaurant.id,
                           source="inferred_order", confidence=0.6)
        first_item = db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id)
        ).first()
        if first_item:
            set_preference(db, user, "favorite_dish", first_item.dish_id,
                           source="inferred_order", confidence=0.5)
    except Exception:
        # Memory must never break a confirmed order.
        pass
    return get_preferences(db, user)


def preference_context(db: Session, user: User) -> str:
    """Compact advisory block injected into the Genie agent system context."""
    prefs = get_preferences(db, user)
    if not prefs:
        return ""
    lines = [f"- {p['key']}={json_value(p['value'])} ({p['source']})" for p in prefs]
    return (
        "Remembered user preferences (advisory; never override diet, allergens, city, or guardrails):\n"
        + "\n".join(lines)
    )


def json_value(value: Any) -> str:
    import json
    return json.dumps(value, ensure_ascii=False)


def apply_search_defaults(db: Session, user: User, params: dict[str, Any]) -> dict[str, Any]:
    """Fill soft search defaults from memory without overriding explicit arguments."""
    prefs = {p["key"]: p["value"] for p in get_preferences(db, user)}
    result = dict(params)
    if result.get("max_price") is None and "preferred_budget" in prefs:
        result["max_price"] = prefs["preferred_budget"]
    if result.get("max_eta_minutes") is None and "max_eta_minutes" in prefs:
        result["max_eta_minutes"] = prefs["max_eta_minutes"]
    return result
