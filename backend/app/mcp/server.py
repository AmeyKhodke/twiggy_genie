from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database import SessionLocal
from app.models import User
from app.schemas.commerce import AddToCartRequest, SearchRestaurantsRequest
from app.services import commerce_service

mcp = FastMCP(
    "Twiggy Genie MCP",
    stateless_http=True,
    json_response=True,
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


def _get_bearer_token(ctx: Context) -> str:
    # Streamable HTTP requests expose the Starlette request in request_context.
    request = getattr(ctx.request_context, "request", None)
    if request is None:
        raise HTTPException(status_code=401, detail="Missing HTTP request context")
    auth = request.headers.get("authorization") or request.headers.get("Authorization")
    if not auth or not auth.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    return auth.split(" ", 1)[1].strip()


def _get_user_from_ctx(ctx: Context, db: Session) -> User:
    token = _get_bearer_token(ctx)
    payload = decode_access_token(token)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token payload")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def _run_with_user(ctx: Context, fn):
    db = SessionLocal()
    try:
        user = _get_user_from_ctx(ctx, db)
        return fn(db, user)
    finally:
        db.close()


@mcp.tool(
    name="search_restaurants",
    description="Search restaurants by city/cuisine/query/rating/price/ETA. Respects the authenticated user's city by default.",
)
def search_restaurants(
    ctx: Context,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    min_rating: float | None = None,
    max_price: float | None = None,
    max_eta_minutes: int | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    req = SearchRestaurantsRequest(
        query=query,
        city=city,
        cuisine=cuisine,
        veg_only=veg_only,
        min_rating=min_rating,
        max_price=max_price,
        max_eta_minutes=max_eta_minutes,
        limit=limit,
    )
    return _run_with_user(ctx, lambda db, user: commerce_service.search_restaurants(db, user, req))


@mcp.tool(name="get_menu", description="Get a restaurant's menu by restaurant_id.")
def get_menu(ctx: Context, restaurant_id: str) -> dict[str, Any]:
    return _run_with_user(ctx, lambda db, user: commerce_service.get_menu(db, restaurant_id, user))


@mcp.tool(name="add_to_cart", description="Add a dish to the authenticated user's cart. Enforces diet/allergen/closed-restaurant rules.")
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> dict[str, Any]:
    req = AddToCartRequest(dish_id=dish_id, quantity=quantity)
    return _run_with_user(ctx, lambda db, user: commerce_service.add_to_cart(db, user, req))


@mcp.tool(name="view_cart", description="View the authenticated user's current cart.")
def view_cart(ctx: Context) -> dict[str, Any]:
    return _run_with_user(ctx, lambda db, user: commerce_service.view_cart(db, user))


@mcp.tool(
    name="preview_order",
    description="Preview the current cart as an order and return a confirmation_id. User must confirm before place_order.",
)
def preview_order(ctx: Context) -> dict[str, Any]:
    return _run_with_user(ctx, lambda db, user: commerce_service.preview_order(db, user))


@mcp.tool(
    name="place_order",
    description="Place an order using a valid, unexpired confirmation_id from preview_order. Never call without confirmation. Set budget_confirmed=true only after the user explicitly confirms a high-value/budget-overage order. Optional max_eta_minutes re-enforces delivery-time constraint.",
)
def place_order(ctx: Context, confirmation_id: str, budget_confirmed: bool = False, max_eta_minutes: int | None = None) -> dict[str, Any]:
    return _run_with_user(ctx, lambda db, user: commerce_service.place_order(db, user, confirmation_id, budget_confirmed, max_eta_minutes))


@mcp.tool(name="track_order", description="Track an order by order_id. Returns current live status, progress, remaining ETA and status timeline (simulated lifecycle).")
def track_order(ctx: Context, order_id: str) -> dict[str, Any]:
    return _run_with_user(ctx, lambda db, user: commerce_service.get_order(db, user, order_id))


@mcp.tool(name="cancel_order", description="Cancel an order by order_id (only while PLACED).")
def cancel_order(ctx: Context, order_id: str) -> dict[str, Any]:
    return _run_with_user(ctx, lambda db, user: commerce_service.cancel_order(db, user, order_id))


def mcp_http_app():
    # Mount this under /mcp in FastAPI.
    return mcp.streamable_http_app()


def mcp_lifespan_context():
    # Required so the mounted streamable HTTP session manager is initialized.
    return mcp.session_manager.run()
