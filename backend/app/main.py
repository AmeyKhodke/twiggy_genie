"""FastAPI entrypoint for Twiggy Genie."""
from __future__ import annotations

from fastapi import Depends, FastAPI
from sqlalchemy.orm import Session

from app.api.commerce import router as commerce_router
from app.database import Base, engine, get_db
from app.models import Profile, User  # noqa: F401 - ensures models are registered
import app.models  # noqa: F401
from app.core.security import get_current_user
from app.schemas.auth import EvalProfileRequest, ProfileResponse, TokenResponse
from app.services.auth_service import create_eval_user_and_token

app = FastAPI(
    title="Twiggy Genie API",
    version="0.1.0",
    description="Commerce API + MCP server for Twiggy Genie.",
)

app.include_router(commerce_router)


@app.on_event("startup")
def on_startup() -> None:
    # Dev convenience: create tables if they don't exist.
    # For production, prefer Alembic migrations.
    Base.metadata.create_all(bind=engine)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "twiggy-genie", "version": "0.1.0"}


@app.post("/api/eval/token", response_model=TokenResponse)
def eval_token(payload: EvalProfileRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Required contract: create fresh user+profile and return bearer token."""
    token = create_eval_user_and_token(db, payload)
    return TokenResponse(token=token)


@app.get("/api/me", response_model=ProfileResponse)
def me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProfileResponse:
    profile = db.get(Profile, current_user.id)
    if not profile:
        # Should not happen for eval users; keeps endpoint safe.
        return ProfileResponse(
            user_id=str(current_user.id),
            diet="unknown",
            allergens=[],
            city="",
            default_budget=None,
            lat=None,
            lng=None,
            is_eval_user=current_user.is_eval_user,
        )
    return ProfileResponse(
        user_id=str(current_user.id),
        diet=profile.diet,
        allergens=profile.allergens or [],
        city=profile.city,
        default_budget=profile.default_budget,
        lat=profile.lat,
        lng=profile.lng,
        is_eval_user=current_user.is_eval_user,
    )


@app.api_route("/mcp", methods=["GET", "POST"])
def mcp_placeholder() -> dict:
    """Reserved required MCP endpoint. Streamable HTTP server replaces this."""
    return {"status": "stub", "detail": "MCP Streamable HTTP server not wired yet"}


@app.get("/mcp/tools")
def mcp_tools() -> list[str]:
    """Lock required tool names for the eval harness / documentation."""
    return [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    ]
