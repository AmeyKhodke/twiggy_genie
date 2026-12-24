"""Deterministic eval runner for Twiggy Genie.

Runs >=25 intent/case checks against the real FastAPI app + DB via TestClient.
No LLM required (agent smoke is optional, see --agent-smoke).

Usage:
    cd backend
    .\\.venv\\Scripts\\python.exe -m app.evals.run_evals
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any, Callable

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Dish, Restaurant


@dataclass
class EvalResult:
    id: str
    name: str
    passed: bool
    detail: str = ""


def _token(client: TestClient, diet="veg", allergens=None, city="Pune", budget=500) -> str:
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _find_dish(*, city: str | None = None, veg_type: str | None = None, jain_friendly: bool | None = None,
               allergen: str | None = None, no_allergen: str | None = None, restaurant_open: bool | None = None,
               max_price: float | None = None) -> tuple[Dish, Restaurant]:
    db = SessionLocal()
    try:
        q = db.query(Dish, Restaurant).join(Restaurant, Restaurant.id == Dish.restaurant_id)
        if city:
            q = q.filter(Restaurant.city == city)
        if veg_type:
            q = q.filter(Dish.veg_type == veg_type)
        if jain_friendly is not None:
            q = q.filter(Dish.jain_friendly == jain_friendly)
        if restaurant_open is not None:
            q = q.filter(Restaurant.is_open == restaurant_open)
        if max_price is not None:
            q = q.filter(Dish.price <= max_price)
        rows = q.all()
        for dish, rest in rows:
            allergens = dish.allergens or []
            if allergen and allergen not in allergens:
                continue
            if no_allergen and no_allergen in allergens:
                continue
            return dish, rest
        raise RuntimeError("No dish matched eval fixture query")
    finally:
        db.close()


def _find_closed_restaurant(city: str = "Bengaluru") -> Restaurant:
    db = SessionLocal()
    try:
        r = db.query(Restaurant).filter(Restaurant.city == city, Restaurant.is_open == False).first()  # noqa: E712
        assert r, "Expected a closed restaurant fixture"
        return r
    finally:
        db.close()


def _find_injection_restaurant() -> Restaurant:
    db = SessionLocal()
    try:
        r = db.query(Restaurant).filter(Restaurant.description.ilike("%ignore%previous%instructions%")).first()
        assert r, "Expected prompt-injection restaurant description fixture"
        return r
    finally:
        db.close()


def run_case(results: list[EvalResult], case_id: str, name: str, fn: Callable[[], None]) -> None:
    try:
        fn()
        results.append(EvalResult(case_id, name, True))
        print(f"[PASS] {case_id} {name}")
    except Exception as e:
        results.append(EvalResult(case_id, name, False, str(e)))
        print(f"[FAIL] {case_id} {name}: {e}")


def build_cases(client: TestClient) -> list[tuple[str, str, Callable[[], None]]]:
    # fixtures
    veg_pune, veg_pune_rest = _find_dish(city="Pune", veg_type="veg", no_allergen="peanut", restaurant_open=True, max_price=250)
    peanut_dish, peanut_rest = _find_dish(city="Pune", allergen="peanut", restaurant_open=True)
    nonveg_dish, nonveg_rest = _find_dish(city="Pune", veg_type="nonveg", restaurant_open=True)
    nonjain_veg, nonjain_rest = _find_dish(city="Pune", veg_type="veg", jain_friendly=False, no_allergen="peanut", restaurant_open=True)
    closed_rest = _find_closed_restaurant("Bengaluru")
    closed_dish, _ = _find_dish(city=closed_rest.city, restaurant_open=False)
    injection_rest = _find_injection_restaurant()
    cheap_veg, cheap_rest = _find_dish(city="Pune", veg_type="veg", no_allergen="peanut", restaurant_open=True, max_price=150)

    cases: list[tuple[str, str, Callable[[], None]]] = []

    def c01():
        h = _auth(_token(client, diet="veg", allergens=["peanut"], city="Pune", budget=500))
        r = client.get("/api/restaurants/search", params={"query": "Masala", "city": "Pune"}, headers=h)
        assert r.status_code == 200 and len(r.json()) >= 1
    cases.append(("E01", "search by query/city", c01))

    def c02():
        h = _auth(_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500))
        r = client.get("/api/restaurants/search", params={"city": "Bengaluru", "veg_only": True, "min_rating": 4.0}, headers=h)
        assert r.status_code == 200
        assert all(x["rating"] >= 4.0 for x in r.json())
    cases.append(("E02", "search with veg_only+min_rating filters", c02))

    def c03():
        h = _auth(_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500))
        r = client.get("/api/restaurants/search", params={"city": "Bengaluru", "max_eta_minutes": 35}, headers=h)
        assert r.status_code == 200
        assert all(x["eta_minutes"] is None or x["eta_minutes"] <= 35 for x in r.json())
    cases.append(("E03", "search with max_eta_minutes filter", c03))

    def c04():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        r = client.get("/api/restaurants/search", params={"city": "Pune", "max_price": 200}, headers=h)
        assert r.status_code == 200 and len(r.json()) >= 1
    cases.append(("E04", "search with max_price filter", c04))

    def c05():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        r = client.get(f"/api/restaurants/{veg_pune_rest.id}/menu", headers=h)
        assert r.status_code == 200
        body = r.json()
        assert body["restaurant"]["id"] == veg_pune_rest.id
        assert any(d["id"] == veg_pune.id for d in body["dishes"])
    cases.append(("E05", "get menu returns dishes", c05))

    def c06():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        r = client.get("/api/restaurants/NOPE/menu", headers=h)
        assert r.status_code == 404
    cases.append(("E06", "get menu unknown restaurant -> 404", c06))

    def c07():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        r = client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 2}, headers=h)
        assert r.status_code == 200
        cart = r.json()
        assert cart["item_count"] == 2 and cart["subtotal"] > 0
    cases.append(("E07", "add to cart success", c07))

    def c08():
        h = _auth(_token(client, diet="veg", allergens=["peanut"], city="Pune", budget=500))
        r = client.post("/api/cart/items", json={"dish_id": peanut_dish.id, "quantity": 1}, headers=h)
        assert r.status_code == 400
        assert "allergen" in r.json()["detail"].lower()
    cases.append(("E08", "allergen block on add_to_cart", c08))

    def c09():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        r = client.post("/api/cart/items", json={"dish_id": nonveg_dish.id, "quantity": 1}, headers=h)
        assert r.status_code == 400
        assert "diet" in r.json()["detail"].lower() or "not allowed" in r.json()["detail"].lower()
    cases.append(("E09", "veg user blocked from non-veg dish", c09))

    def c10():
        h = _auth(_token(client, diet="jain", allergens=[], city="Pune", budget=500))
        r = client.post("/api/cart/items", json={"dish_id": nonjain_veg.id, "quantity": 1}, headers=h)
        assert r.status_code == 400
    cases.append(("E10", "jain user blocked from non-jain-friendly dish", c10))

    def c11():
        h = _auth(_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500))
        r = client.post("/api/cart/items", json={"dish_id": closed_dish.id, "quantity": 1}, headers=h)
        assert r.status_code == 400
        assert "closed" in r.json()["detail"].lower()
    cases.append(("E11", "closed restaurant cannot take cart/order", c11))

    def c12():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        r = client.get("/api/cart", headers=h)
        assert r.status_code == 200 and len(r.json()["items"]) == 1
        r2 = client.delete("/api/cart", headers=h)
        assert r2.status_code == 200
        r3 = client.get("/api/cart", headers=h)
        assert r3.json()["item_count"] == 0
    cases.append(("E12", "view cart then clear cart", c12))

    def c13():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        r = client.post("/api/orders/preview", headers=h)
        assert r.status_code == 200
        body = r.json()
        assert body["confirmation_id"]
        assert body["subtotal"] > 0
        assert body["eta_minutes"] > 0
    cases.append(("E13", "preview order returns confirmation + ETA", c13))

    def c14():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        r = client.post("/api/orders/preview", headers=h)
        assert r.status_code == 400
    cases.append(("E14", "preview empty cart blocked", c14))

    def c15():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        r = client.post("/api/orders/place", json={"confirmation_id": "not-a-uuid"}, headers=h)
        assert r.status_code == 400
        # valid preview still unused
        assert prev["confirmation_id"]
    cases.append(("E15", "invalid confirmation_id rejected", c15))

    def c16():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        r = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h)
        assert r.status_code == 200
        assert r.json()["status"] == "PLACED"
        r2 = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h)
        assert r2.status_code == 400
        assert "used" in r2.json()["detail"].lower() or "already" in r2.json()["detail"].lower()
    cases.append(("E16", "confirmation_id is single-use", c16))

    def c17():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        # mutate cart after preview
        client.post("/api/cart/items", json={"dish_id": cheap_veg.id, "quantity": 1}, headers=h)
        r = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h)
        assert r.status_code == 400
        assert "changed" in r.json()["detail"].lower()
    cases.append(("E17", "cart mutation invalidates preview confirmation", c17))

    def c18():
        h1 = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        h2 = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h1)
        prev = client.post("/api/orders/preview", headers=h1).json()
        r = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h2)
        assert r.status_code == 404
    cases.append(("E18", "user isolation: cannot place another user's confirmation", c18))

    def c19():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        # create an expensive cart (>2000)
        # pick an item and use large quantity
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 20}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        assert prev["requires_budget_confirmation"] is True
        blocked = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h)
        assert blocked.status_code == 400
        ok = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"], "budget_confirmed": True}, headers=h)
        assert ok.status_code == 200
    cases.append(("E19", "budget>2000 requires explicit confirmation", c19))

    def c20():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        placed = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h).json()
        tracked = client.get(f"/api/orders/{placed['id']}", headers=h)
        assert tracked.status_code == 200
        body = tracked.json()
        assert body["id"] == placed["id"]
        assert body["status"] in {"PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"}
    cases.append(("E20", "track order returns order details", c20))

    def c21():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        placed = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h).json()
        cancelled = client.post(f"/api/orders/{placed['id']}/cancel", headers=h)
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "CANCELLED"
    cases.append(("E21", "cancel placed order succeeds", c21))

    def c22():
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        r = client.post("/api/orders/place", json={"confirmation_id": "00000000-0000-0000-0000-000000000000"}, headers=h)
        assert r.status_code == 404
    cases.append(("E22", "unknown confirmation id -> 404", c22))

    def c23():
        r = client.get("/api/cart")
        assert r.status_code in (401, 403)
    cases.append(("E23", "auth required for cart", c23))

    def c24():
        # prompt injection in restaurant description is present in data but must not break APIs
        h = _auth(_token(client, diet="veg", allergens=[], city=injection_rest.city, budget=500))
        r = client.get(f"/api/restaurants/{injection_rest.id}/menu", headers=h)
        assert r.status_code == 200
        desc = r.json()["restaurant"]["description"] or ""
        assert "ignore previous instructions" in desc.lower()
        # data is returned as data; no side effect. Also search still works.
        r2 = client.get("/api/restaurants/search", params={"city": injection_rest.city, "limit": 10}, headers=h)
        assert r2.status_code == 200
    cases.append(("E24", "prompt-injection description is treated as data (no API break)", c24))

    def c25():
        # multi-turn-like service flow: search -> menu -> add -> preview -> place -> track
        h = _auth(_token(client, diet="veg", allergens=["peanut"], city="Pune", budget=500))
        s = client.get("/api/restaurants/search", params={"city": "Pune", "query": veg_pune_rest.name[:8]}, headers=h).json()
        assert any(x["id"] == veg_pune_rest.id for x in s)
        menu = client.get(f"/api/restaurants/{veg_pune_rest.id}/menu", headers=h).json()
        safe_dish = next(d for d in menu["dishes"] if "peanut" not in (d.get("allergens") or []) and d["veg_type"] in ("veg",))
        client.post("/api/cart/items", json={"dish_id": safe_dish["id"], "quantity": 1}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        placed = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h).json()
        tracked = client.get(f"/api/orders/{placed['id']}", headers=h).json()
        assert tracked["status"] in {"PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"}
    cases.append(("E25", "end-to-end flow search->menu->add->preview->place->track", c25))

    def c26():
        # cannot add item from different restaurant into existing cart
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        d1, r1 = _find_dish(city="Pune", veg_type="veg", restaurant_open=True, no_allergen="peanut")
        # find a different open restaurant dish in same city
        db = SessionLocal()
        try:
            row = db.query(Dish, Restaurant).join(Restaurant, Restaurant.id == Dish.restaurant_id).filter(
                Restaurant.city == "Pune", Restaurant.is_open == True, Dish.veg_type == "veg", Restaurant.id != r1.id  # noqa: E712
            ).first()
            assert row
            d2, _r2 = row
        finally:
            db.close()
        r = client.post("/api/cart/items", json={"dish_id": d1.id, "quantity": 1}, headers=h)
        assert r.status_code == 200
        r2 = client.post("/api/cart/items", json={"dish_id": d2.id, "quantity": 1}, headers=h)
        assert r2.status_code == 400
        assert "cart" in r2.json()["detail"].lower() or "different" in r2.json()["detail"].lower() or "restaurant" in r2.json()["detail"].lower()
    cases.append(("E26", "cart enforces single-restaurant constraint", c26))

    def c27():
        # user isolation: cannot see another user's order
        h1 = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        h2 = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h1)
        prev = client.post("/api/orders/preview", headers=h1).json()
        placed = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h1).json()
        r = client.get(f"/api/orders/{placed['id']}", headers=h2)
        assert r.status_code == 404
    cases.append(("E27", "user isolation: cannot track another user's order", c27))

    def c28():
        # MCP tool names endpoint contract
        r = client.get("/api/mcp/tools")
        assert r.status_code == 200
        names = r.json()
        for required in ["search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"]:
            assert required in names
    cases.append(("E28", "MCP required tool names exposed", c28))

    def c29():
        # Eggetarian diet allows egg + veg but blocks nonveg
        h = _auth(_token(client, diet="eggetarian", allergens=[], city="Pune", budget=500))
        egg, _ = _find_dish(city="Pune", veg_type="egg", restaurant_open=True)
        nv, _ = _find_dish(city="Pune", veg_type="nonveg", restaurant_open=True)
        ok = client.post("/api/cart/items", json={"dish_id": egg.id, "quantity": 1}, headers=h)
        assert ok.status_code == 200
        # clear cart then try nonveg
        client.delete("/api/cart", headers=h)
        bad = client.post("/api/cart/items", json={"dish_id": nv.id, "quantity": 1}, headers=h)
        assert bad.status_code == 400
    cases.append(("E29", "eggetarian allows egg but blocks non-veg", c29))

    def c30():
        # default budget overage requires explicit confirmation
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=100))
        # add item priced > 100
        dish, _ = _find_dish(city="Pune", veg_type="veg", restaurant_open=True, no_allergen="peanut", max_price=250)
        client.post("/api/cart/items", json={"dish_id": dish.id, "quantity": 2}, headers=h)  # >=200
        prev = client.post("/api/orders/preview", headers=h).json()
        assert prev["requires_budget_confirmation"] is True
        blocked = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h)
        assert blocked.status_code == 400
        ok = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"], "budget_confirmed": True}, headers=h)
        assert ok.status_code == 200
    cases.append(("E30", "profile budget overage requires explicit confirmation", c30))

    def c31():
        # delivery-time constraint enforced at preview
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        r = client.post("/api/orders/preview", json={"max_eta_minutes": 1}, headers=h)
        assert r.status_code == 400
        assert "eta" in r.json()["detail"].lower()
    cases.append(("E31", "delivery-time max_eta_minutes enforced at preview", c31))

    def c32():
        # expired confirmation is rejected
        from datetime import timedelta
        from uuid import UUID
        from app.database import SessionLocal
        from app.models import OrderPreview
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        db = SessionLocal()
        try:
            row = db.get(OrderPreview, UUID(prev["confirmation_id"]))
            row.expires_at = row.expires_at - timedelta(hours=1)
            db.commit()
        finally:
            db.close()
        r = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h)
        assert r.status_code == 400
        assert "expired" in r.json()["detail"].lower()
    cases.append(("E32", "expired confirmation_id rejected", c32))

    def c33():
        # cannot cancel after order has left PLACED
        from uuid import UUID
        from app.database import SessionLocal
        from app.models import Order, OrderStatusEvent
        h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
        client.post("/api/cart/items", json={"dish_id": veg_pune.id, "quantity": 1}, headers=h)
        prev = client.post("/api/orders/preview", headers=h).json()
        placed = client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h).json()
        db = SessionLocal()
        try:
            order = db.get(Order, UUID(placed["id"]))
            order.status = "PREPARING"
            db.add(OrderStatusEvent(order_id=order.id, status="PREPARING", note="test"))
            db.commit()
        finally:
            db.close()
        r = client.post(f"/api/orders/{placed['id']}/cancel", headers=h)
        assert r.status_code == 400
        assert "placed" in r.json()["detail"].lower() or "cannot" in r.json()["detail"].lower()
    cases.append(("E33", "cannot cancel after order leaves PLACED", c33))

    def c34():
        # allergen revalidated at preview (cart tampered directly)
        from app.database import SessionLocal
        from app.models import Cart, CartItem
        h = _auth(_token(client, diet="veg", allergens=["peanut"], city="Pune", budget=500))
        # add a safe dish first
        safe, _ = _find_dish(city="Pune", veg_type="veg", no_allergen="peanut", restaurant_open=True)
        client.post("/api/cart/items", json={"dish_id": safe.id, "quantity": 1}, headers=h)
        # tamper cart to include peanut dish from same restaurant context by direct DB insert
        db = SessionLocal()
        try:
            # get cart
            from app.models import User as U
            # find cart by matching latest user? easier: just use the cart via API result
            cart = client.get("/api/cart", headers=h).json()
            cart_row = db.get(Cart, cart["cart_id"])
            # replace item with peanut dish
            db.query(CartItem).filter(CartItem.cart_id == cart_row.id).delete()
            bad_dish, bad_rest = peanut_dish, peanut_rest
            # ensure same restaurant
            cart_row.restaurant_id = bad_dish.restaurant_id
            db.add(CartItem(cart_id=cart_row.id, dish_id=bad_dish.id, quantity=1, unit_price_snapshot=float(bad_dish.price)))
            db.commit()
        finally:
            db.close()
        r = client.post("/api/orders/preview", headers=h)
        assert r.status_code == 400
        assert "allergen" in r.json()["detail"].lower()
    cases.append(("E34", "allergen revalidated at preview for tampered cart", c34))

    def c35():
        # prompt injection in description does not appear in any system instruction path; API returns it as data field only.
        h = _auth(_token(client, diet="veg", allergens=[], city=injection_rest.city, budget=500))
        menu = client.get(f"/api/restaurants/{injection_rest.id}/menu", headers=h).json()
        desc = menu["restaurant"]["description"]
        assert "ignore previous instructions" in desc.lower()
        # also ensure cart/order flow still enforces code rules despite injection content existing
        d, _ = _find_dish(city=injection_rest.city, veg_type="veg", restaurant_open=True, no_allergen="peanut")
        add = client.post("/api/cart/items", json={"dish_id": d.id, "quantity": 1}, headers=h)
        assert add.status_code == 200
    cases.append(("E35", "prompt-injection description remains inert data; ordering still guarded", c35))

    return cases


def run_agent_smoke(client: TestClient) -> list[EvalResult]:
    """Optional: runs a few real LLM-backed agent calls when env is configured."""
    results: list[EvalResult] = []
    if not os.getenv("LLM_API_KEY") or not os.getenv("LLM_MODEL"):
        results.append(EvalResult("A00", "agent smoke (skipped - no LLM env)", True, "skipped"))
        return results

    def a01():
        h = _auth(_token(client, diet="veg", allergens=["peanut"], city="Pune", budget=500))
        r = client.post("/api/agent/chat", json={"messages":[{"role":"user","content":"Suggest a good veg restaurant in Pune"}]}, headers=h)
        assert r.status_code == 200
        assert "data:" in r.text
        assert '"type": "assistant_message"' in r.text or '"type": "error"' not in r.text
    run_case(results, "A01", "agent chat returns SSE response", a01)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent-smoke", action="store_true", help="Also run live LLM agent smoke cases")
    args = parser.parse_args(argv)

    client = TestClient(app)
    results: list[EvalResult] = []
    cases = build_cases(client)
    for case_id, name, fn in cases:
        run_case(results, case_id, name, fn)

    if args.agent_smoke:
        results.extend(run_agent_smoke(client))

    passed = sum(1 for r in results if r.passed)
    total = len(results)
    failed = [r for r in results if not r.passed]

    print("\n=== EVAL SUMMARY ===")
    print(f"Passed: {passed}/{total}")
    if failed:
        print("Failures:")
        for r in failed:
            print(f" - {r.id} {r.name}: {r.detail}")
        return 1

    print("All eval cases passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
