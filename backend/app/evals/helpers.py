"""Shared helpers for deterministic and LLM-backed evaluation suites."""
from __future__ import annotations

import contextvars
import time
from dataclasses import dataclass
from typing import Callable

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models import Dish, Restaurant

# Commerce tool endpoints exercised by both REST eval cases and the MCP-mapped agent tools.
TOOL_ENDPOINTS = ("/api/restaurants", "/api/cart", "/api/orders", "/mcp")

_CURRENT_RESULT: contextvars.ContextVar[EvalResult | None] = contextvars.ContextVar(
    "twiggy_eval_result", default=None
)


class CountingTestClient(TestClient):
    """TestClient that records requests so eval metrics can count tool calls & guardrail blocks."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.request_log: list[tuple[str, str, int]] = []

    def request(self, method, url, *args, **kwargs):
        resp = super().request(method, url, *args, **kwargs)
        self.request_log.append((str(method), str(url), resp.status_code))
        return resp


@dataclass
class EvalResult:
    id: str
    name: str
    passed: bool
    detail: str = ""
    latency_ms: float = 0.0
    tool_calls: int = 0
    guardrail_blocks: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    constraint_violations: int = 0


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


def record_metrics(
    *,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    constraint_violations: int = 0,
    tool_calls: int | None = None,
    guardrail_blocks: int | None = None,
) -> None:
    """Attach metrics from an eval case (used by the live agent suite)."""
    res = _CURRENT_RESULT.get()
    if res is None:
        return
    res.prompt_tokens += prompt_tokens
    res.completion_tokens += completion_tokens
    res.constraint_violations += constraint_violations
    if tool_calls is not None:
        res.tool_calls = tool_calls
    if guardrail_blocks is not None:
        res.guardrail_blocks = guardrail_blocks


def run_case(
    results: list[EvalResult],
    case_id: str,
    name: str,
    fn: Callable[[], None] | Callable[[], str],
    *,
    client: CountingTestClient | None = None,
    agent_metrics: bool = False,
) -> None:
    """Run one case, measuring latency, tool calls and guardrail blocks."""
    res = EvalResult(case_id, name, True)
    token = _CURRENT_RESULT.set(res)
    started = time.perf_counter()
    log_start = len(client.request_log) if client else 0
    try:
        detail = fn() or ""
        res.detail = str(detail)
        res.passed = True
        print(f"[PASS] {case_id} {name}")
    except Exception as e:
        res.detail = str(e)
        res.passed = False
        print(f"[FAIL] {case_id} {name}: {e}")
    finally:
        res.latency_ms = round((time.perf_counter() - started) * 1000, 2)
        if client and not agent_metrics:
            calls = client.request_log[log_start:]
            tool_calls = [c for c in calls if c[1].startswith(TOOL_ENDPOINTS) and "/stream" not in c[1]]
            res.tool_calls = len(tool_calls)
            res.guardrail_blocks = sum(1 for _, _, status in tool_calls if 400 <= status < 500)
        if not res.passed:
            res.constraint_violations += 1
        results.append(res)
        _CURRENT_RESULT.reset(token)
