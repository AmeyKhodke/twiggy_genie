"""External MCP client verification against a live deployed Twiggy Genie server.

Uses only public HTTP + MCP Streamable HTTP endpoints (/health, /api/eval/token,
and /mcp) via the official MCP Python SDK—no local DB access required.

Usage:
    cd backend
    .\\.venv\\Scripts\\python.exe -u -m app.evals.verify_live_mcp --base-url https://twiggy-genie-backend-r5el.onrender.com
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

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


def _error_text(result: Any) -> str:
    if getattr(result, "isError", False):
        return " ".join(str(getattr(c, "text", c)) for c in (result.content or []))
    return ""


def _parse_json_content(result: Any) -> Any:
    err = _error_text(result)
    if err:
        raise AssertionError(f"Unexpected MCP error: {err}")
    texts = [getattr(c, "text", "") for c in (result.content or []) if getattr(c, "text", "")]
    if not texts:
        return None
    if len(texts) == 1:
        return json.loads(texts[0])
    # FastMCP returns one TextContent per list element when returning a list.
    return [json.loads(t) for t in texts]


async def verify_live_mcp(base_url: str) -> None:
    base = base_url.rstrip("/")
    mcp_url = f"{base}/mcp/"

    # 1. Health check (also wakes Render free tier if cold).
    async with httpx.AsyncClient(base_url=base, timeout=60.0) as client:
        health = await client.get("/health")
        assert health.status_code == 200, f"/health failed: {health.status_code} {health.text}"
        print(f"[PASS] GET /health -> {health.json()}", flush=True)

        tok_resp = await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500},
        )
        assert tok_resp.status_code == 200, f"/api/eval/token failed: {tok_resp.status_code} {tok_resp.text}"
        token = tok_resp.json()["token"]
        print("[PASS] POST /api/eval/token -> bearer token issued", flush=True)

    auth_headers = {"Authorization": f"Bearer {token}"}

    # 2. Full 8-tool auth matrix (no auth + invalid token) over JSON-RPC HTTP.
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as raw_client:
        for name, args in AUTH_MATRIX_ARGS.items():
            for label, hdrs in (("no-auth", {}), ("invalid-token", {"Authorization": "Bearer invalid.jwt.token"})):
                resp = await raw_client.post(
                    mcp_url,
                    headers={**hdrs, "Accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
                )
                body_lower = resp.text.lower()
                is_rejected = resp.status_code == 401 or (
                    resp.status_code == 200 and '"iserror":true' in body_lower.replace(" ", "")
                )
                assert is_rejected and any(k in body_lower for k in ("401", "bearer", "invalid", "unauthorized")), (
                    name, label, resp.status_code, resp.text[:300]
                )
    print("[PASS] 8-tool auth matrix -> missing & invalid tokens rejected on all 8 tools", flush=True)

    # 3. Real MCP SDK session: discovery + search + menu + guardrails + full ordering flow.
    async with httpx.AsyncClient(headers=auth_headers, timeout=30.0, follow_redirects=True) as http_client:
        async with streamable_http_client(mcp_url, http_client=http_client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()

                tools_resp = await session.list_tools()
                tools = [t.name for t in tools_resp.tools]
                assert set(tools) == REQUIRED_TOOLS, f"Unexpected tools: {tools}"
                print(f"[PASS] tools/list -> {sorted(tools)}", flush=True)

                search_res = await session.call_tool("search_restaurants", {"city": "Pune", "veg_only": True, "limit": 10})
                restaurants = _parse_json_content(search_res)
                if isinstance(restaurants, dict):
                    restaurants = [restaurants]
                open_rests = [r for r in restaurants if r.get("is_open")]
                assert open_rests, f"No open restaurants found in Pune: {restaurants}"

                peanut_dish = None
                safe_dish = None
                for rest in open_rests[:5]:
                    menu_res = await session.call_tool("get_menu", {"restaurant_id": rest["id"]})
                    menu = _parse_json_content(menu_res)
                    for d in menu.get("dishes", []):
                        allergens = [a.lower() for a in (d.get("allergens") or [])]
                        if d.get("veg_type") == "veg" and "peanut" in allergens and peanut_dish is None:
                            peanut_dish = d
                        if d.get("veg_type") == "veg" and "peanut" not in allergens and float(d.get("price", 9999)) <= 300 and safe_dish is None:
                            safe_dish = d
                    if peanut_dish and safe_dish:
                        break

                assert safe_dish is not None, "Could not find a safe veg dish under 300"
                print(f"[PASS] search_restaurants + get_menu -> safe dish {safe_dish['id']} ({safe_dish['name']})", flush=True)

                if peanut_dish is not None:
                    blocked = await session.call_tool("add_to_cart", {"dish_id": peanut_dish["id"], "quantity": 1})
                    err = _error_text(blocked)
                    assert "allergen" in err.lower(), f"Expected allergen block for {peanut_dish['id']}, got: {err}"
                    print(f"[PASS] allergen guardrail -> blocked {peanut_dish['id']} ({peanut_dish['name']})", flush=True)

                early = await session.call_tool("place_order", {"confirmation_id": "00000000-0000-0000-0000-000000000000"})
                assert _error_text(early), "place_order must fail without valid preview confirmation"
                print("[PASS] confirmation gate -> early place_order rejected", flush=True)

                added = _parse_json_content(await session.call_tool("add_to_cart", {"dish_id": safe_dish["id"], "quantity": 1}))
                assert added["item_count"] == 1
                cart = _parse_json_content(await session.call_tool("view_cart", {}))
                assert cart["item_count"] == 1
                print(f"[PASS] add_to_cart + view_cart -> item_count={cart['item_count']} subtotal={cart['subtotal']}", flush=True)

                preview = _parse_json_content(await session.call_tool("preview_order", {}))
                conf_id = preview["confirmation_id"]
                print(f"[PASS] preview_order -> confirmation_id={conf_id} eta={preview['eta_minutes']}min", flush=True)

                order = _parse_json_content(await session.call_tool("place_order", {"confirmation_id": conf_id}))
                assert order["status"] == "PLACED"
                print(f"[PASS] place_order -> order_id={order['id']} status={order['status']}", flush=True)

                replay = await session.call_tool("place_order", {"confirmation_id": conf_id})
                assert _error_text(replay), "Confirmation id must be single-use"
                print("[PASS] single-use confirmation -> replay rejected", flush=True)

                tracked = _parse_json_content(await session.call_tool("track_order", {"order_id": order["id"]}))
                assert tracked["id"] == order["id"]
                cancelled = _parse_json_content(await session.call_tool("cancel_order", {"order_id": order["id"]}))
                assert cancelled["status"] == "CANCELLED"
                print(f"[PASS] track_order + cancel_order -> status={cancelled['status']}", flush=True)
                print("\nALL LIVE MCP CHECKS PASSED", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify live deployed /mcp endpoint using the MCP SDK.")
    parser.add_argument(
        "--base-url",
        default="https://twiggy-genie-backend-r5el.onrender.com",
        help="Base URL of the deployed backend (default: Render deployment).",
    )
    args = parser.parse_args(argv)
    asyncio.run(verify_live_mcp(args.base_url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
