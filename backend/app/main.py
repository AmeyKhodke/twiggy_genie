"""FastAPI entrypoint for Twiggy Genie."""
from __future__ import annotations

from contextlib import asynccontextmanager

import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.api.agent import router as agent_router
from app.api.auth import router as auth_router
from app.api.commerce import router as commerce_router
from app.api.preferences import router as preferences_router
from app.database import Base, SessionLocal, engine, get_db
from app.models import Profile, Restaurant, User  # noqa: F401 - ensures models are registered
import app.models  # noqa: F401
from app.core.security import get_current_user
from app.mcp.server import mcp_http_app, mcp_lifespan_context
from app.schemas.auth import EvalProfileRequest, ProfileResponse, TokenResponse
from app.services.auth_service import create_eval_user_and_token, profile_response

mcp_asgi_app = mcp_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create tables and seed the dataset once on a fresh database (idempotent).
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Restaurant).count() == 0:
            from app.seed.seed_data import seed

            seed(db)
    finally:
        db.close()
    # Start MCP session manager (required by streamable HTTP app).
    async with mcp_lifespan_context():
        yield


app = FastAPI(
    title="Twiggy Genie API",
    version="0.1.0",
    description="Commerce API + MCP server for Twiggy Genie.",
    lifespan=lifespan,
)

class _McpTrailingSlashMiddleware:
    """Serve /mcp directly without a 307 redirect to /mcp/ for strict MCP clients."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") == "/mcp":
            scope = {**scope, "path": "/mcp/", "raw_path": b"/mcp/"}
        await self.app(scope, receive, send)


_frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
app.add_middleware(_McpTrailingSlashMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys([
        _frontend_url,
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ])),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_origin_regex=r"https://[a-zA-Z0-9-]+\.vercel\.app",
)

app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(agent_router)
app.include_router(preferences_router)


# (startup handled by lifespan above)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "twiggy-genie", "version": "0.1.0"}


@app.get("/v1/models")
def models() -> dict:
    """OpenAI-compatible model listing (used by LLM health checks)."""
    model = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
    return {"object": "list", "data": [{"id": model, "object": "model", "owned_by": "twiggy-genie"}]}


@app.post("/api/eval/token", response_model=TokenResponse)
def eval_token(payload: EvalProfileRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Required contract: create fresh user+profile and return bearer token."""
    token = create_eval_user_and_token(db, payload)
    return TokenResponse(token=token)


@app.get("/api/me", response_model=ProfileResponse)
def me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProfileResponse:
    profile = db.get(Profile, current_user.id)
    if not profile:
        # Should not happen; keeps endpoint safe.
        return ProfileResponse(
            user_id=str(current_user.id),
            email=current_user.email,
            diet="unknown",
            allergens=[],
            city="",
            address_text=None,
            default_budget=None,
            lat=None,
            lng=None,
            is_eval_user=current_user.is_eval_user,
        )
    return profile_response(current_user, profile)


@app.get("/api/mcp/tools")
def mcp_tools() -> list[str]:
    """Required tool names (also exposed by the MCP server)."""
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


# Mount real MCP Streamable HTTP app at /mcp (required path).
app.mount("/mcp", mcp_asgi_app)
