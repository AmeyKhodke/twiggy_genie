"""Shared helpers for deterministic and LLM-backed evaluation suites."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from fastapi.testclient import TestClient

from app.database import SessionLocal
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


def run_case(results: list[EvalResult], case_id: str, name: str, fn: Callable[[], None] | Callable[[], str]) -> None:
    try:
        detail = fn() or ""
        results.append(EvalResult(case_id, name, True, str(detail)))
        print(f"[PASS] {case_id} {name}")
    except Exception as e:
        results.append(EvalResult(case_id, name, False, str(e)))
        print(f"[FAIL] {case_id} {name}: {e}")
