from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_required_mcp_tool_names_locked():
    r = client.get("/mcp/tools")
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
