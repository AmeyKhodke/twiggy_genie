"""M1 real signup/login and editable profile/address tests."""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.evals.helpers import _auth, _find_dish
from app.main import app


def _unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


def _signup_body(**overrides):
    body = {
        "email": _unique_email(),
        "password": "strongpass123",
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Pune",
        "address_text": "12 Baner Road, Pune",
        "default_budget": 450,
    }
    body.update(overrides)
    return body


def test_signup_login_and_profile():
    client = TestClient(app)
    email = _unique_email("signup")
    r = client.post("/api/auth/signup", json=_signup_body(email=email))
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    h = _auth(token)

    me = client.get("/api/me", headers=h)
    assert me.status_code == 200, me.text
    profile = me.json()
    assert profile["email"] == email
    assert profile["address_text"] == "12 Baner Road, Pune"
    assert profile["diet"] == "veg"
    assert profile["allergens"] == ["peanut"]
    assert profile["city"] == "Pune"
    assert profile["default_budget"] == 450.0
    assert profile["is_eval_user"] is False
    assert profile["lat"] and profile["lng"]

    # Duplicate email, bad email, unsupported city, short password.
    assert client.post("/api/auth/signup", json=_signup_body(email=email)).status_code == 409
    assert client.post("/api/auth/signup", json=_signup_body(email="not-an-email")).status_code == 400
    assert client.post("/api/auth/signup", json=_signup_body(email=_unique_email("city"), city="Atlantis")).status_code == 400
    assert client.post("/api/auth/signup", json=_signup_body(email=_unique_email("pw"), password="123")).status_code == 422

    # Login (case-insensitive email) and wrong credentials.
    login = client.post("/api/auth/login", json={"email": email.upper(), "password": "strongpass123"})
    assert login.status_code == 200, login.text
    assert client.get("/api/me", headers=_auth(login.json()["token"])).json()["user_id"] == profile["user_id"]
    assert client.post("/api/auth/login", json={"email": email, "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "strongpass123"}).status_code == 401

    # Eval users have no password and cannot log in.
    eval_token = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 500},
    ).json()["token"]
    assert client.get("/api/me", headers=_auth(eval_token)).json()["is_eval_user"] is True

    # Editable profile / address (PATCH and PUT), auth required.
    assert client.patch("/api/me", json={"diet": "jain"}).status_code == 401
    patch = client.patch(
        "/api/me",
        json={
            "diet": "nonveg",
            "allergens": ["soy", "Gluten"],
            "address_text": "55 MG Road, Bengaluru",
            "city": "Bengaluru",
            "default_budget": 700,
        },
        headers=h,
    )
    assert patch.status_code == 200, patch.text
    updated = patch.json()
    assert updated["diet"] == "nonveg"
    assert updated["allergens"] == ["gluten", "soy"]
    assert updated["address_text"] == "55 MG Road, Bengaluru"
    assert updated["city"] == "Bengaluru"
    assert updated["default_budget"] == 700.0
    assert updated["lat"] != profile["lat"]  # city-center coordinates updated with city

    put = client.put("/api/me", json={"allergens": []}, headers=h)
    assert put.status_code == 200
    assert put.json()["allergens"] == []


def test_updated_profile_enforces_guardrails():
    client = TestClient(app)
    signup = client.post("/api/auth/signup", json=_signup_body(email=_unique_email("guard")))
    assert signup.status_code == 200, signup.text
    token = signup.json()["token"]
    h = _auth(token)

    peanut_dish, _ = _find_dish(city="Pune", allergen="peanut", veg_type="veg")
    blocked = client.post("/api/cart/items", json={"dish_id": peanut_dish.id, "quantity": 1}, headers=h)
    assert blocked.status_code == 400
    assert "allergen" in blocked.json()["detail"].lower()

    # Remove peanut allergen -> now allowed for this signed-up user.
    assert client.patch("/api/me", json={"allergens": []}, headers=h).status_code == 200
    assert client.post("/api/cart/items", json={"dish_id": peanut_dish.id, "quantity": 1}, headers=h).status_code == 200

    # Switch to jain -> non-jain-friendly dish in cart is now blocked.
    non_jain, _ = _find_dish(city="Pune", veg_type="veg", jain_friendly=False, restaurant_open=True)
    assert client.patch("/api/me", json={"diet": "jain", "allergens": []}, headers=h).status_code == 200
    assert client.post("/api/cart/items", json={"dish_id": non_jain.id, "quantity": 1}, headers=h).status_code == 400
