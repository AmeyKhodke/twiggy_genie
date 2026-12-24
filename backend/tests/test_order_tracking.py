"""G3 live order tracking: status timeline, simulator progression, SSE stream, isolation."""
from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient

from app.evals.helpers import _auth, _find_dish, _token
from app.main import app
from app.services import commerce_service


def _place_order(client: TestClient, token: str) -> dict:
    h = _auth(token)
    dish, _ = _find_dish(city="Pune", veg_type="veg", restaurant_open=True)
    assert client.post("/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=h).status_code == 200
    preview = client.post("/api/orders/preview", headers=h)
    assert preview.status_code == 200, preview.text
    placed = client.post("/api/orders/place", json={"confirmation_id": preview.json()["confirmation_id"]}, headers=h)
    assert placed.status_code == 200, placed.text
    return placed.json()


FAST_DELAYS = {k: 0.15 for k in commerce_service.STATUS_FLOW}


def test_order_timeline_and_simulator_progress(monkeypatch):
    monkeypatch.setattr(commerce_service, "STATUS_DELAYS_SECONDS", FAST_DELAYS)
    client = TestClient(app)
    h = _auth(_token(client))
    order = _place_order(client, h["Authorization"].split(" ", 1)[1])
    oid = order["id"]

    assert order["status"] == "PLACED"
    assert order["status_progress"] == 10
    assert order["is_terminal"] is False
    assert order["restaurant_name"]
    assert [e["status"] for e in order["events"]] == ["PLACED"]
    assert order["remaining_eta_minutes"] and order["remaining_eta_minutes"] > 0
    assert order["estimated_delivery_at"]

    time.sleep(0.35)
    mid = client.get(f"/api/orders/{oid}", headers=h)
    assert mid.status_code == 200, mid.text
    body = mid.json()
    assert body["status"] in {"ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"}
    statuses = [e["status"] for e in body["events"]]
    assert statuses == sorted(statuses, key=commerce_service.STATUS_FLOW.index)
    assert body["status_progress"] == commerce_service.STATUS_PROGRESS[body["status"]]

    time.sleep(0.8)
    final = client.get(f"/api/orders/{oid}", headers=h).json()
    assert final["status"] == "DELIVERED"
    assert final["is_terminal"] is True
    assert final["status_progress"] == 100
    assert final["remaining_eta_minutes"] == 0
    assert [e["status"] for e in final["events"]] == commerce_service.STATUS_FLOW
    assert client.post(f"/api/orders/{oid}/cancel", headers=h).status_code == 400

    # Terminal orders do not emit duplicate status events.
    time.sleep(0.1)
    again = client.get(f"/api/orders/{oid}", headers=h).json()
    assert len(again["events"]) == len(commerce_service.STATUS_FLOW)


def test_list_orders_and_user_isolation():
    client = TestClient(app)
    h1 = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
    h2 = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
    assert client.get("/api/orders").status_code == 401
    assert client.get("/api/orders", headers=h1).json() == []
    assert client.get("/api/orders", headers=h2).json() == []

    order = _place_order(client, h1["Authorization"].split(" ", 1)[1])
    listed = client.get("/api/orders", headers=h1)
    assert listed.status_code == 200
    assert [o["id"] for o in listed.json()] == [order["id"]]
    assert client.get("/api/orders", headers=h2).json() == []
    assert client.get(f"/api/orders/{order['id']}", headers=h2).status_code == 404
    assert client.get(f"/api/orders/{order['id']}/stream", headers=h2).status_code == 404
    assert client.get(f"/api/orders/{order['id']}/stream").status_code == 401


def test_live_order_sse_stream(monkeypatch):
    monkeypatch.setattr(commerce_service, "STATUS_DELAYS_SECONDS", FAST_DELAYS)
    monkeypatch.setattr(commerce_service, "ORDER_STREAM_POLL_SECONDS", 0.05)
    client = TestClient(app)
    token = _token(client, diet="veg", allergens=[], city="Pune", budget=500)
    h = _auth(token)
    order = _place_order(client, token)

    res = client.get(f"/api/orders/{order['id']}/stream", headers=h)
    assert res.status_code == 200, res.text
    assert "text/event-stream" in res.headers["content-type"]

    events = []
    for block in res.text.strip().split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))

    statuses = [ev["order"]["status"] for ev in events if ev["type"] == "order_status"]
    assert statuses[0] == "PLACED"
    assert "DELIVERED" in statuses
    assert statuses == sorted(statuses, key=commerce_service.STATUS_FLOW.index)
    assert any(ev["type"] == "done" and ev["status"] == "DELIVERED" for ev in events)
    assert all(ev["type"] != "error" for ev in events)
