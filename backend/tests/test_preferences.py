"""G2 preference memory tests: persistence, isolation, safety, and order inference."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.agent.tools import PREFERENCE_TOOL_DEFINITIONS, TOOL_DEFINITIONS, execute_tool
from app.database import SessionLocal
from app.evals.helpers import _auth, _find_dish, _token
from app.main import app
from app.services import preferences as pref_service


def test_preferences_crud_and_isolation():
    client = TestClient(app)
    h1 = _auth(_token(client, diet="veg", allergens=["peanut"], city="Pune", budget=500))
    h2 = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))

    assert client.get("/api/preferences", headers=h1).json() == {"preferences": []}
    assert client.get("/api/preferences").status_code == 401

    saved = client.post("/api/preferences", json={"key": "favorite_cuisine", "value": "Biryani"}, headers=h1)
    assert saved.status_code == 200, saved.text
    assert saved.json()["value"] == "Biryani"
    assert saved.json()["source"] == "explicit"

    # Same user sees it; another user does not.
    assert client.get("/api/preferences", headers=h1).json()["preferences"][0]["key"] == "favorite_cuisine"
    assert client.get("/api/preferences", headers=h2).json() == {"preferences": []}

    # Update + extra preferences
    assert client.post("/api/preferences", json={"key": "favorite_cuisine", "value": "South Indian"}, headers=h1).status_code == 200
    assert client.post("/api/preferences", json={"key": "preferred_budget", "value": 300}, headers=h1).status_code == 200
    assert client.post("/api/preferences", json={"key": "disliked_ingredients", "value": ["Coriander", "onion"]}, headers=h1).status_code == 200
    prefs = {p["key"]: p["value"] for p in client.get("/api/preferences", headers=h1).json()["preferences"]}
    assert prefs == {
        "favorite_cuisine": "South Indian",
        "preferred_budget": 300.0,
        "disliked_ingredients": ["coriander", "onion"],
    }

    assert client.delete("/api/preferences/favorite_cuisine", headers=h1).status_code == 200
    assert client.delete("/api/preferences/favorite_cuisine", headers=h1).status_code == 404
    assert client.delete("/api/preferences/favorite_cuisine", headers=h2).status_code == 404


def test_preferences_cannot_override_safety_profile():
    client = TestClient(app)
    h = _auth(_token(client, diet="veg", allergens=["peanut"], city="Pune", budget=500))

    for key in ("diet", "allergens", "city", "address"):
        bad = client.post("/api/preferences", json={"key": key, "value": "nonveg"}, headers=h)
        assert bad.status_code == 400, (key, bad.text)
    assert client.post("/api/preferences", json={"key": "unknown_key", "value": 1}, headers=h).status_code == 400
    assert client.post("/api/preferences", json={"key": "favorite_cuisine", "value": "Martian"}, headers=h).status_code == 400
    assert client.post("/api/preferences", json={"key": "preferred_budget", "value": -5}, headers=h).status_code == 400

    # Even with a remembered favorite dish that contains peanut, guardrail still blocks it.
    peanut_dish, _ = _find_dish(city="Pune", allergen="peanut", veg_type="veg")
    assert client.post("/api/preferences", json={"key": "favorite_dish", "value": peanut_dish.id}, headers=h).status_code == 200
    blocked = client.post("/api/cart/items", json={"dish_id": peanut_dish.id, "quantity": 1}, headers=h)
    assert blocked.status_code == 400
    assert "allergen" in blocked.json()["detail"].lower()


def test_order_inference_and_agent_preference_tools():
    client = TestClient(app)
    h = _auth(_token(client, diet="veg", allergens=[], city="Pune", budget=500))
    dish, rest = _find_dish(city="Pune", veg_type="veg", restaurant_open=True)
    assert client.post("/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=h).status_code == 200
    prev = client.post("/api/orders/preview", headers=h).json()
    assert client.post("/api/orders/place", json={"confirmation_id": prev["confirmation_id"]}, headers=h).status_code == 200

    prefs = {p["key"]: p for p in client.get("/api/preferences", headers=h).json()["preferences"]}
    assert prefs["favorite_cuisine"]["value"] == rest.cuisine
    assert prefs["favorite_restaurant"]["value"] == rest.id
    assert prefs["favorite_dish"]["value"] == dish.id
    assert all(p["source"] == "inferred_order" for p in prefs.values())

    # Explicit preference wins over later inferred order habits.
    assert client.post("/api/preferences", json={"key": "favorite_cuisine", "value": "Desserts"}, headers=h).status_code == 200
    assert client.post("/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=h).status_code == 200
    prev2 = client.post("/api/orders/preview", headers=h).json()
    assert client.post("/api/orders/place", json={"confirmation_id": prev2["confirmation_id"]}, headers=h).status_code == 200
    prefs_after = {p["key"]: p for p in client.get("/api/preferences", headers=h).json()["preferences"]}
    assert prefs_after["favorite_cuisine"]["value"] == "Desserts"
    assert prefs_after["favorite_cuisine"]["source"] == "explicit"

    # Agent preference tools execute through the same service; MCP 8-tool set stays untouched.
    from uuid import UUID
    from app.core.security import decode_access_token
    from app.models import User
    db = SessionLocal()
    try:
        user = db.get(User, UUID(decode_access_token(h["Authorization"].split(" ", 1)[1])["sub"]))
        tool_names = {t["function"]["name"] for t in PREFERENCE_TOOL_DEFINITIONS}
        assert tool_names == {"get_preferences", "remember_preference", "forget_preference"}
        assert not (tool_names & {t["function"]["name"] for t in TOOL_DEFINITIONS})
        assert execute_tool(db, user, "get_preferences", {})["preferences"]
        remember = execute_tool(db, user, "remember_preference", {"key": "spice_preference", "value": "mild"})
        assert remember["value"] == "mild"
        assert execute_tool(db, user, "forget_preference", {"key": "spice_preference"})["status"] == "ok"
        # Soft search defaults do not override explicit arguments.
        execute_tool(db, user, "remember_preference", {"key": "preferred_budget", "value": 150})
        defaults = pref_service.apply_search_defaults(db, user, {"city": "Pune"})
        assert defaults["max_price"] == 150.0
        explicit = pref_service.apply_search_defaults(db, user, {"city": "Pune", "max_price": 400})
        assert explicit["max_price"] == 400
    finally:
        db.close()
