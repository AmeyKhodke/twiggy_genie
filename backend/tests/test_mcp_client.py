"""Real MCP Streamable HTTP client verification (M3).

Starts the real FastAPI app on a local port via uvicorn and connects with the
official MCP Python client SDK (the same protocol used by MCP Inspector, Cursor
and Claude Desktop). Verifies:
  - exact 8 tools exposed by /mcp
  - full 8-tool authentication matrix (no auth + invalid token)
  - complete ordering flow over MCP, including preview -> confirmation gate
  - guardrail enforcement over MCP (allergen block, confirmation gate)
"""
from __future__ import annotations

import asyncio
import socket
import threading
import time
from typing import Any

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.evals.helpers import _auth, _find_dish, _token
from app.main import app

REQUIRED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}

# Minimal valid argument shapes for the 8-tool auth matrix.
AUTH_MATRIX_ARGS: dict[str, dict[str, Any]] = {
    "search_restaurants": {"city": "Pune"},
    "get_menu": {"restaurant_id": "R001"},
    "add_to_cart": {"dish_id": "D0001"},
    "view_cart": {},
    "preview_order": {},
    "place_order": {"confirmation_id": "does-not-exist"},
    "track_order": {"order_id": "00000000-0000-0000-0000-000000000000"},
    "cancel_order": {"order_id": "00000000-0000-0000-0000-000000000000"},
}


@pytest.fixture(scope="module")
def live_server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{base_url}/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.05)
    else:
        raise RuntimeError("Live test server did not start")
    yield base_url
    server.should_exit = True
    thread.join(timeout=5)


async def _mcp_request(url: str, headers: dict[str, str], fn) -> Any:
    async with httpx.AsyncClient(headers=headers, timeout=30.0) as http_client:
        async with streamable_http_client(url, http_client=http_client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await fn(session)


async def _list_tools(url: str, headers: dict[str, str]) -> list[str]:
    async def op(session):
        res = await session.list_tools()
        return [t.name for t in res.tools]

    return await _mcp_request(url, headers, op)


async def _call_tool(url: str, headers: dict[str, str], name: str, args: dict[str, Any]) -> Any:
    async def op(session):
        return await session.call_tool(name, args)

    return await _mcp_request(url, headers, op)


def _call(url: str, headers: dict[str, str], name: str, args: dict[str, Any]) -> Any:
    return asyncio.run(_call_tool(url, headers, name, args))


def _error_text(result) -> str:
    if getattr(result, "isError", False):
        return " ".join(
            str(getattr(c, "text", c))
            for c in (result.content or [])
        )
    return ""


def test_mcp_external_client_tools_auth_matrix_and_order_flow(live_server: str):
    url = f"{live_server}/mcp"
    client = httpx.Client(base_url=live_server)
    token = _token(client, diet="veg", allergens=["peanut"], city="Pune", budget=500)
    auth_headers = _auth(token)

    # 1. Tool discovery from a real MCP client.
    tools = asyncio.run(_list_tools(url, auth_headers))
    assert set(tools) == REQUIRED_TOOLS, tools

    # 2. Full 8-tool auth matrix: no token and invalid token must be rejected.
    for name, args in AUTH_MATRIX_ARGS.items():
        for headers in ({}, _auth("invalid.jwt.token")):
            try:
                res = _call(url, headers, name, args)
                err = _error_text(res)
                assert err, f"{name} succeeded without valid auth: {res}"
                assert ("401" in err or "bearer" in err.lower() or "invalid" in err.lower() or "unauthorized" in err.lower()), err
            except Exception as exc:
                msg = str(exc).lower()
                assert "401" in msg or "bearer" in msg or "unauthorized" in msg or "invalid" in msg, (name, exc)

    # 3. Full authenticated ordering flow through the real MCP client.
    search = _call(url, auth_headers, "search_restaurants", {"city": "Pune", "limit": 5})
    assert not _error_text(search), _error_text(search)
    assert search.content, "Expected restaurant results"

    peanut_dish, _ = _find_dish(city="Pune", veg_type="veg", allergen="peanut", restaurant_open=True)
    blocked = _call(url, auth_headers, "add_to_cart", {"dish_id": peanut_dish.id})
    assert "allergen" in _error_text(blocked).lower(), blocked

    safe_dish, safe_rest = _find_dish(
        city="Pune", veg_type="veg", no_allergen="peanut", restaurant_open=True, max_price=200
    )
    menu = _call(url, auth_headers, "get_menu", {"restaurant_id": safe_rest.id})
    assert not _error_text(menu), _error_text(menu)

    # place_order must fail before preview_order issues a confirmation id.
    early = _call(url, auth_headers, "place_order", {"confirmation_id": "not-a-real-confirmation"})
    assert _error_text(early), "place_order must not succeed without a valid confirmation"

    added = _call(url, auth_headers, "add_to_cart", {"dish_id": safe_dish.id, "quantity": 1})
    assert not _error_text(added), _error_text(added)

    cart = _call(url, auth_headers, "view_cart", {})
    assert not _error_text(cart), _error_text(cart)

    preview = _call(url, auth_headers, "preview_order", {})
    assert not _error_text(preview), _error_text(preview)
    import json

    preview_payload = json.loads(preview.content[0].text)
    conf_id = preview_payload["confirmation_id"]

    placed = _call(url, auth_headers, "place_order", {"confirmation_id": conf_id})
    assert not _error_text(placed), _error_text(placed)
    order = json.loads(placed.content[0].text)
    assert order["status"] == "PLACED", order

    # Confirmation id is single-use.
    replay = _call(url, auth_headers, "place_order", {"confirmation_id": conf_id})
    assert _error_text(replay), "Confirmation id must not be reusable"

    tracked = _call(url, auth_headers, "track_order", {"order_id": order["id"]})
    assert not _error_text(tracked), _error_text(tracked)
    assert json.loads(tracked.content[0].text)["id"] == order["id"]

    cancelled = _call(url, auth_headers, "cancel_order", {"order_id": order["id"]})
    assert not _error_text(cancelled), _error_text(cancelled)
    assert json.loads(cancelled.content[0].text)["status"] == "CANCELLED"
