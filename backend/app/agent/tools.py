from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import User
from app.schemas.commerce import AddToCartRequest, SearchRestaurantsRequest, UpdateCartItemRequest
from app.services import commerce_service, preferences as pref_service


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_restaurants",
            "description": (
                "Search restaurants in user's city by name/cuisine query, veg_only, rating, "
                "max_price, max_eta_minutes. Query matches restaurant name/cuisine, NOT dish names; "
                "use get_menu for dishes. Cuisines: North Indian, South Indian, Biryani, Chinese, "
                "Seafood, Desserts, Street Food, Healthy."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": ["string", "null"]},
                    "city": {"type": ["string", "null"]},
                    "cuisine": {"type": ["string", "null"]},
                    "veg_only": {"type": ["boolean", "null"]},
                    "min_rating": {"type": ["number", "null"]},
                    "max_price": {"type": ["number", "null"]},
                    "max_eta_minutes": {"type": ["integer", "null"]},
                    "limit": {"type": ["integer", "null"], "default": 10},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_menu",
            "description": "Get menu for a restaurant by restaurant_id.",
            "parameters": {
                "type": "object",
                "properties": {"restaurant_id": {"type": "string"}},
                "required": ["restaurant_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_to_cart",
            "description": "Add dish by exact dish_id (D####) from get_menu with positive quantity >= 1. To reduce quantity or remove an item, use update_cart_item or clear_cart.",
            "parameters": {
                "type": "object",
                "properties": {
                    "dish_id": {"type": "string"},
                    "quantity": {"type": ["integer", "null"], "default": 1, "minimum": 1, "maximum": 20},
                },
                "required": ["dish_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "view_cart",
            "description": "View current cart.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preview_order",
            "description": "Preview current cart and get confirmation_id + ETA. Must be shown before ordering. Pass max_eta_minutes if user gave a delivery-time limit.",
            "parameters": {
                "type": "object",
                "properties": {"max_eta_minutes": {"type": ["integer", "null"]}},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "place_order",
            "description": "Place order using confirmation_id from preview_order. Only after explicit user confirmation. Set budget_confirmed=true only when required and user confirmed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "confirmation_id": {"type": "string"},
                    "budget_confirmed": {"type": ["boolean", "null"], "default": False},
                    "max_eta_minutes": {"type": ["integer", "null"]},
                },
                "required": ["confirmation_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "track_order",
            "description": "Track live order status, progress, remaining ETA and status timeline by order_id.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_order",
            "description": "Cancel order by order_id (only while PLACED).",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
                "additionalProperties": False,
            },
        },
    },
]


# Agent-only cart-edit tools for multi-turn updates (kept separate from TOOL_DEFINITIONS
# so the MCP server exposes only the 8 required commerce tools).
CART_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "update_cart_item",
            "description": "Set exact quantity for a dish already in the cart (quantity=0 removes the item; use e.g. quantity=1 to reduce from 2 to 1). Use exact dish_id from current cart or get_menu.",
            "parameters": {
                "type": "object",
                "properties": {
                    "dish_id": {"type": "string"},
                    "quantity": {"type": "integer", "minimum": 0, "maximum": 20},
                },
                "required": ["dish_id", "quantity"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clear_cart",
            "description": "Remove all items from the user's cart (useful when switching restaurants or starting fresh).",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_orders",
            "description": "List the user's recent/active orders with order_id, status, restaurant_name, total, and ETA. Use when tracking orders without an explicit order_id.",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": ["integer", "null"], "default": 5}},
                "additionalProperties": False,
            },
        },
    },
]


# G2-only agent tools. Kept separate from TOOL_DEFINITIONS so the MCP server
# continues to expose exactly the 8 required commerce tools.
PREFERENCE_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_preferences",
            "description": "Read the user's remembered taste preferences (advisory; never overrides diet/allergens/city).",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember_preference",
            "description": (
                "Save a user preference that persists across sessions. Allowed keys: "
                "favorite_cuisine (North Indian, South Indian, Biryani, Chinese, Seafood, Desserts, Street Food, Healthy), "
                "spice_preference (mild|medium|spicy), preferred_budget (positive number), "
                "max_eta_minutes (positive int), favorite_restaurant (R###), favorite_dish (D####), "
                "disliked_ingredients (list of strings). Never store diet/allergens/city here."
            ),
            "parameters": {
                "type": "object",
                "properties": {"key": {"type": "string"}, "value": {}},
                "required": ["key", "value"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget_preference",
            "description": "Remove a remembered preference by key.",
            "parameters": {
                "type": "object",
                "properties": {"key": {"type": "string"}},
                "required": ["key"],
                "additionalProperties": False,
            },
        },
    },
]


def execute_tool(db: Session, user: User, name: str, arguments: dict[str, Any]) -> dict[str, Any] | list[dict[str, Any]]:
    args = {k: v for k, v in (arguments or {}).items() if v is not None}
    if name == "get_preferences":
        return {"preferences": pref_service.get_preferences(db, user)}
    if name == "remember_preference":
        return pref_service.set_preference(db, user, args["key"], (arguments or {}).get("value"), source="explicit")
    if name == "forget_preference":
        return pref_service.delete_preference(db, user, args["key"])
    if name == "search_restaurants":
        req = SearchRestaurantsRequest(**(pref_service.apply_search_defaults(db, user, args)))
        return commerce_service.search_restaurants(db, user, req)
    if name == "get_menu":
        return commerce_service.get_menu(db, args["restaurant_id"], user)
    if name == "add_to_cart":
        req = AddToCartRequest(**args)
        return commerce_service.add_to_cart(db, user, req)
    if name == "update_cart_item":
        req = UpdateCartItemRequest(**args)
        return commerce_service.update_cart_item(db, user, req)
    if name == "clear_cart":
        return commerce_service.clear_cart(db, user)
    if name == "list_orders":
        return commerce_service.list_orders(db, user, limit=int(args.get("limit") or 5))
    if name == "view_cart":
        return commerce_service.view_cart(db, user)
    if name == "preview_order":
        return commerce_service.preview_order(db, user, args.get("max_eta_minutes"))
    if name == "place_order":
        return commerce_service.place_order(db, user, args["confirmation_id"], bool(args.get("budget_confirmed", False)), args.get("max_eta_minutes"))
    if name == "track_order":
        return commerce_service.get_order(db, user, args["order_id"])
    if name == "cancel_order":
        return commerce_service.cancel_order(db, user, args["order_id"])
    raise ValueError(f"Unknown tool: {name}")
