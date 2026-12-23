from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_required_mcp_tool_names_locked():
    r = client.get("/api/mcp/tools")
    assert r.status_code == 200
    assert r.json() == [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    ]


def test_eval_token_contract_shape_is_enforced():
    # Wrong diet must fail validation (contract is locked)
    r = client.post("/api/eval/token", json={"diet": "unknown", "city": "Delhi"})
    assert r.status_code == 422


def test_eval_token_creates_fresh_user_and_returns_bearer_token():
    r = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    )
    assert r.status_code == 200
    body = r.json()
    assert list(body.keys()) == ["token"]
    assert isinstance(body["token"], str) and body["token"]

    me = client.get("/api/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200
    profile = me.json()
    assert profile["diet"] == "veg"
    assert profile["allergens"] == ["peanut"]
    assert profile["city"] == "Bengaluru"
    assert profile["is_eval_user"] is True
