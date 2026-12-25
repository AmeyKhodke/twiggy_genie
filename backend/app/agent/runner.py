from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.prompts import SYSTEM_PROMPT
from app.agent.tools import CART_TOOL_DEFINITIONS, PREFERENCE_TOOL_DEFINITIONS, TOOL_DEFINITIONS, execute_tool
from app.models import OrderPreview, Profile, User
from app.services.commerce_service import list_orders, view_cart
from app.services.preferences import get_preferences, preference_context

MAX_STEPS = 12
_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
_ENV_MTIME: float | None = _ENV_PATH.stat().st_mtime if _ENV_PATH.exists() else None


def _reload_env_if_changed() -> None:
    """Reload backend/.env when edited on disk so dev servers pick up new LLM keys/models."""
    global _ENV_MTIME
    if not _ENV_PATH.exists():
        return
    mtime = _ENV_PATH.stat().st_mtime
    if _ENV_MTIME != mtime:
        load_dotenv(_ENV_PATH, override=True)
        _ENV_MTIME = mtime


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def _llm_config() -> dict[str, str | None]:
    _reload_env_if_changed()
    return {
        "api_key": os.getenv("LLM_API_KEY"),
        "model": os.getenv("LLM_MODEL"),
        "base_url": os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1",
    }


def _llm_candidates() -> list[dict[str, str]]:
    primary = _llm_config()
    candidates: list[dict[str, str]] = []
    if primary["api_key"] and primary["model"] and primary["base_url"]:
        candidates.append({
            "api_key": primary["api_key"],
            "model": primary["model"],
            "base_url": primary["base_url"],
        })
    fb_models_raw = os.getenv("LLM_FALLBACK_MODEL") or ""
    fb_key = os.getenv("LLM_FALLBACK_API_KEY") or primary["api_key"]
    fb_base = os.getenv("LLM_FALLBACK_BASE_URL") or primary["base_url"]
    if fb_models_raw and fb_key and fb_base:
        seen = {(c["model"], c["base_url"]) for c in candidates}
        for fb_model in (m.strip() for m in fb_models_raw.split(",")):
            if fb_model and (fb_model, fb_base) not in seen:
                candidates.append({"api_key": fb_key, "model": fb_model, "base_url": fb_base})
                seen.add((fb_model, fb_base))
    return candidates


def _profile_context(db: Session, user: User) -> str:
    profile = db.get(Profile, user.id)
    if not profile:
        return "User profile: unknown."
    context = (
        "User profile (enforce strictly): "
        f"diet={profile.diet}, allergens={profile.allergens or []}, city={profile.city}, "
        f"address={profile.address_text or 'not provided'}, default_budget={profile.default_budget}, "
        f"address_lat={profile.lat}, address_lng={profile.lng}. "
        "Do not expose internal IDs unnecessarily except when needed for tool calls."
    )
    remembered = preference_context(db, user)
    return context + ("\n" + remembered if remembered else "")


def _cart_context(db: Session, user: User) -> str:
    """Provide exact current cart dish IDs/quantities and active preview so multi-turn edits save tool calls."""
    try:
        cart = view_cart(db, user)
    except Exception:
        return "Current cart: unknown."
    if not cart.get("items"):
        return "Current cart: empty."
    items_desc = "; ".join(
        f"{i['dish_id']} ({i['dish_name']}) qty={i['quantity']} @ Rs {i['unit_price']:.0f}"
        for i in cart["items"]
    )
    text = (
        f"Current cart: restaurant={cart.get('restaurant_id')} ({cart.get('restaurant_name')}), "
        f"items=[{items_desc}], subtotal=Rs {cart.get('subtotal', 0):.0f}."
    )
    try:
        preview = db.scalar(
            select(OrderPreview)
            .where(
                OrderPreview.user_id == user.id,
                OrderPreview.consumed_at.is_(None),
                OrderPreview.expires_at > datetime.now(timezone.utc),
            )
            .order_by(OrderPreview.created_at.desc())
        )
        if preview:
            snap = preview.cart_snapshot_json or {}
            text += (
                f" Active preview: confirmation_id={preview.confirmation_id}, "
                f"eta={preview.eta_minutes}min, total=Rs {float(preview.total):.0f}, "
                f"requires_budget_confirmation={bool(snap.get('requires_budget_confirmation'))}."
            )
    except Exception:
        pass
    return text


def _format_order_items(order: dict[str, Any]) -> str:
    items = order.get("items") or []
    if not items:
        return "none"
    return ", ".join(
        f"{i.get('dish_name')} ({i.get('dish_id')}) x{i.get('quantity')} @ Rs {float(i.get('unit_price') or 0):.0f}"
        for i in items
    )


def _orders_context(db: Session, user: User) -> str:
    """Provide recent/active order IDs, items, and live statuses so chat tracking always sees UI-placed orders."""
    try:
        orders = list_orders(db, user, limit=3)
    except Exception:
        return "Recent orders: unknown."
    if not orders:
        return "Recent orders: none."
    parts = [
        f"order_id={o.get('id')} restaurant={o.get('restaurant_name') or o.get('restaurant_id')} "
        f"status={o.get('status')} total=Rs {float(o.get('total') or 0):.0f} "
        f"eta={o.get('remaining_eta_minutes') if o.get('remaining_eta_minutes') is not None else o.get('eta_minutes')}min "
        f"items=[{_format_order_items(o)}]"
        for o in orders
    ]
    return "Recent orders: [" + "; ".join(parts) + "]."


def _ist_tz():
    try:
        return ZoneInfo("Asia/Kolkata")
    except (ZoneInfoNotFoundError, Exception):
        return timezone(timedelta(hours=5, minutes=30))


def _to_ist_label(value: Any) -> str | None:
    if value is None:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")) if not isinstance(value, datetime) else value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(_ist_tz()).strftime("%I:%M %p IST")
    except Exception:
        return None


def _meal_context(db: Session, user: User) -> str:
    """Time-of-day + light seasonal context for 'what should I eat now?' suggestions."""
    now = datetime.now(_ist_tz())

    hour = now.hour
    if 5 <= hour < 11:
        slot, ideas = "Breakfast", "idli/dosa/poha/upma/paratha, light chai-friendly meals"
    elif 11 <= hour < 16:
        slot, ideas = "Lunch", "thali/biryani/rice bowls/dal, filling balanced meals"
    elif 16 <= hour < 19:
        slot, ideas = "Evening snacks", "chaat/pakora/sandwich/rolls, light bites"
    else:
        slot, ideas = "Dinner", "curry/biryani/noodles/roti combos, comforting dinner meals"

    month = now.month
    if month in (3, 4, 5, 6):
        season = "hot summer — prefer lighter, hydrating, less heavy options"
    elif month in (7, 8, 9):
        season = "monsoon — warm, freshly cooked comfort food is appealing"
    else:
        season = "cooler weather — warm hearty meals work well"

    profile = db.get(Profile, user.id)
    city = profile.city if profile else "the user's city"
    return (
        f"Current context (IST): {now.strftime('%A, %I:%M %p')}, meal slot={slot}, season={season}, city={city}. "
        f"If the user asks what to eat now/right now, suggest {slot.lower()}-appropriate options ({ideas}) "
        "that fit their diet/allergens/budget; use tools to find real dishes."
    )


def _parse_duration(value: str | None) -> float:
    """Parse Groq rate-limit reset strings like '615ms', '3.2s', '1m5s'."""
    if not value:
        return 0.0
    total = 0.0
    for num, unit in re.findall(r"([\d.]+)\s*(ms|s|m|h)", value.lower()):
        factor = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}[unit]
        total += float(num) * factor
    return total


class _RateLimiter:
    """Pace LLM calls using Groq rate-limit headers to avoid 429 bursts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_allowed = 0.0
        self._min_spacing = 0.75

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next_allowed - now)
            self._next_allowed = max(self._next_allowed, now) + self._min_spacing
        if delay > 0:
            time.sleep(delay)

    def note_response(self, resp: httpx.Response) -> None:
        rem = resp.headers.get("x-ratelimit-remaining-tokens")
        reset = resp.headers.get("x-ratelimit-reset-tokens")
        if rem is None:
            return
        try:
            remaining = float(rem)
        except ValueError:
            return
        if remaining < 1500:
            pace = min(12.0, max(1.0, _parse_duration(reset)) + 0.5)
            with self._lock:
                self._next_allowed = max(self._next_allowed, time.monotonic() + pace)


_RATE_LIMITER = _RateLimiter()


def _extract_error_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict) and isinstance(data.get("error"), dict):
            msg = data["error"].get("message")
            if msg:
                return str(msg)
    except Exception:
        pass
    return resp.text[:500]


def _raw_retry_delay(resp: httpx.Response) -> float:
    retry_after = resp.headers.get("retry-after")
    if retry_after:
        try:
            return float(retry_after) + 0.5
        except ValueError:
            pass
    match = re.search(r"try again in ([\d.]+)\s*(ms|s|m|h)", resp.text, re.I)
    if match:
        amount = float(match.group(1))
        unit = match.group(2).lower()
        factor = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}[unit]
        return amount * factor + 0.5
    return 4.0


def _is_long_or_daily_limit(resp: httpx.Response, delay: float) -> bool:
    body = resp.text.lower()
    if any(k in body for k in ("per day", "tpd", "rpd", "daily")):
        return True
    return delay > 12.0


def _call_single_provider(
    client: httpx.Client,
    cfg: dict[str, str],
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> dict[str, Any]:
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
    payload: dict[str, Any] = {
        "model": cfg["model"],
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": 0.2,
    }
    # Groq gpt-oss models spend tokens on hidden reasoning; keep it short so
    # the model reliably emits a visible final answer / tool call.
    if "gpt-oss" in cfg["model"].lower():
        payload["reasoning_effort"] = os.getenv("LLM_REASONING_EFFORT", "low")

    for attempt in range(2):
        _RATE_LIMITER.wait()
        resp = client.post(url, headers=headers, json=payload)
        _RATE_LIMITER.note_response(resp)
        if resp.status_code == 429:
            delay = _raw_retry_delay(resp)
            if attempt == 0 and not _is_long_or_daily_limit(resp, delay):
                time.sleep(min(12.0, delay))
                continue
            raise RuntimeError(f"LLM rate limit (429): {_extract_error_message(resp)}")
        if resp.status_code >= 400:
            raise RuntimeError(f"LLM error {resp.status_code}: {resp.text[:500]}")
        return resp.json()
    raise RuntimeError("LLM rate limit (429): rate limit exceeded after retry")


def _chat_completion(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
    candidates = _llm_candidates()
    if not candidates:
        raise RuntimeError("LLM is not configured. Set LLM_API_KEY and LLM_MODEL in backend/.env.")

    last_rate_limit: RuntimeError | None = None
    with httpx.Client(timeout=30.0) as client:
        for cfg in candidates:
            try:
                return _call_single_provider(client, cfg, messages, tools)
            except RuntimeError as exc:
                if "LLM rate limit (429)" in str(exc):
                    last_rate_limit = exc
                    continue
                raise
    assert last_rate_limit is not None
    raise last_rate_limit


def _compact_for_llm(name: str, result: Any) -> str:
    """Send a token-efficient version of tool results to the LLM.

    Full JSON is still emitted in the SSE tool_result event for the UI trace.
    """
    try:
        if name == "search_restaurants" and isinstance(result, list):
            lines = [
                "|".join([
                    str(r.get("id")),
                    str(r.get("name")),
                    str(r.get("cuisine")),
                    str(r.get("rating")),
                    f"eta={r.get('eta_minutes')}",
                    f"open={r.get('is_open')}",
                    str(r.get("description") or "")[:100],
                ])
                for r in result[:6]
            ]
            return "\n".join(lines) or "No restaurants matched."
        if name == "get_menu" and isinstance(result, dict):
            r = result.get("restaurant") or {}
            head = "|".join([
                "RESTAURANT", str(r.get("id")), str(r.get("name")),
                str(r.get("cuisine")), str(r.get("rating")),
                f"open={r.get('is_open')}", f"eta={r.get('eta_minutes')}",
                str(r.get("description") or "")[:160],
            ])
            dish_lines = [
                "|".join([
                    str(d.get("id")), str(d.get("name")), str(d.get("price")),
                    str(d.get("veg_type")), f"allergens={d.get('allergens')}",
                    f"jain={d.get('jain_friendly')}", f"prep={d.get('prep_minutes')}",
                    f"spice={d.get('spice_level')}",
                ])
                for d in result.get("dishes", [])
            ]
            return head + "\nDISH_ID|NAME|PRICE|VEG|ALLERGENS|JAIN|PREP|SPICE\n" + "\n".join(dish_lines)
        if name == "list_orders" and isinstance(result, list):
            lines = [
                "|".join([
                    str(o.get("id")),
                    str(o.get("restaurant_name") or o.get("restaurant_id")),
                    str(o.get("status")),
                    f"total={o.get('total')}",
                    f"eta={o.get('remaining_eta_minutes') if o.get('remaining_eta_minutes') is not None else o.get('eta_minutes')}min",
                    f"est_ist={_to_ist_label(o.get('estimated_delivery_at'))}",
                    f"items=[{_format_order_items(o)}]",
                ])
                for o in result[:5]
            ]
            return "\n".join(lines) or "No orders found."
        if name in {"place_order", "track_order", "cancel_order"} and isinstance(result, dict):
            enriched = dict(result)
            ist_label = _to_ist_label(enriched.get("estimated_delivery_at"))
            if ist_label:
                enriched["estimated_delivery_ist"] = ist_label
            return json.dumps(enriched, ensure_ascii=False, default=str)[:4000]
        return json.dumps(result, ensure_ascii=False, default=str)[:4000]
    except Exception:
        return json.dumps(result, ensure_ascii=False, default=str)[:4000]


def run_agent_chat(db: Session, user: User, messages: list[dict[str, str]]) -> Iterator[str]:
    """Yield SSE events for a single chat turn."""
    cfg = _llm_config()
    if not cfg["api_key"] or not cfg["model"]:
        yield _sse({
            "type": "error",
            "message": "LLM is not configured. Set LLM_API_KEY and LLM_MODEL in backend/.env (and LLM_BASE_URL if using Groq/OpenRouter).",
        })
        return

    # Build conversation
    llm_messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": _profile_context(db, user)},
        {"role": "system", "content": _cart_context(db, user)},
        {"role": "system", "content": _orders_context(db, user)},
        {"role": "system", "content": _meal_context(db, user)},
    ]
    # include only user/assistant text messages from client (bounded history)
    history = [
        {"role": m["role"], "content": m["content"][:900]}
        for m in messages
        if m.get("role") in {"user", "assistant"} and isinstance(m.get("content"), str)
    ][-6:]
    llm_messages.extend(history)

    yield _sse({"type": "status", "message": "Thinking..."})

    seen_calls: set[tuple[str, str]] = set()
    active_tools = TOOL_DEFINITIONS + PREFERENCE_TOOL_DEFINITIONS + CART_TOOL_DEFINITIONS
    retried_tool_schema = False

    try:
        for _ in range(MAX_STEPS):
            try:
                completion = _chat_completion(llm_messages, active_tools)
            except RuntimeError as exc:
                if "tool_use_failed" in str(exc) and not retried_tool_schema:
                    retried_tool_schema = True
                    llm_messages.append({
                        "role": "system",
                        "content": (
                            "Your previous tool call failed schema validation. Use exact dish_id from the current cart/menu "
                            "(never 'D####'), keep add_to_cart quantity >= 1, and use update_cart_item (quantity=0 removes) "
                            "or clear_cart for quantity reductions/removals."
                        ),
                    })
                    continue
                raise
            usage = completion.get("usage") or {}
            if usage:
                yield _sse({
                    "type": "usage",
                    "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                    "completion_tokens": int(usage.get("completion_tokens") or 0),
                    "total_tokens": int(usage.get("total_tokens") or 0),
                })
            choice = completion["choices"][0]["message"]
            tool_calls = choice.get("tool_calls") or []
            content = choice.get("content")

            if tool_calls:
                # append assistant message with tool calls
                llm_messages.append({
                    "role": "assistant",
                    "content": content or "",
                    "tool_calls": tool_calls,
                })
                executed_names: list[tuple[str, dict[str, Any]]] = []
                for tc in tool_calls:
                    name = tc["function"]["name"]
                    raw_args = tc["function"].get("arguments") or "{}"
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                    except json.JSONDecodeError:
                        args = {}
                    yield _sse({"type": "tool_call", "name": name, "arguments": args})
                    executed_names.append((name, args))
                    sig = (name, json.dumps(args, sort_keys=True, default=str))
                    if sig in seen_calls:
                        # Prevent the LLM from looping on identical tool calls.
                        err = {
                            "error": (
                                f"Duplicate {name} call with identical arguments already returned above. "
                                "Reuse that result, choose different arguments, or answer now."
                            )
                        }
                        yield _sse({"type": "tool_result", "name": name, "ok": False, "result": err})
                        llm_messages.append({
                            "role": "tool",
                            "tool_call_id": tc.get("id"),
                            "name": name,
                            "content": json.dumps(err, ensure_ascii=False),
                        })
                        continue
                    seen_calls.add(sig)
                    try:
                        result = execute_tool(db, user, name, args)
                        yield _sse({"type": "tool_result", "name": name, "ok": True, "result": result})
                        # G3: push live order snapshot so the UI can start/refresh tracking.
                        if name in {"place_order", "cancel_order", "track_order"} and isinstance(result, dict) and "status" in result:
                            yield _sse({"type": "order_status", "order": result})
                        llm_messages.append({
                            "role": "tool",
                            "tool_call_id": tc.get("id"),
                            "name": name,
                            "content": _compact_for_llm(name, result),
                        })
                    except Exception as e:
                        err = {"error": str(e)}
                        yield _sse({"type": "tool_result", "name": name, "ok": False, "result": err})
                        llm_messages.append({
                            "role": "tool",
                            "tool_call_id": tc.get("id"),
                            "name": name,
                            "content": json.dumps(err, ensure_ascii=False),
                        })

                # after tools, also emit current cart + preference snapshots for UI panel
                try:
                    cart = view_cart(db, user)
                    yield _sse({"type": "cart", "cart": cart})
                except Exception:
                    pass
                if any(name in {"remember_preference", "forget_preference"} for name, _ in executed_names):
                    try:
                        yield _sse({"type": "preferences", "preferences": get_preferences(db, user)})
                    except Exception:
                        pass
                continue

            # final assistant message
            final_text = re.sub(r"<think>.*?</think>\s*", "", content or "", flags=re.DOTALL).strip()
            # simple chunking for streaming feel
            chunk_size = 80
            for i in range(0, len(final_text), chunk_size):
                yield _sse({"type": "assistant_delta", "delta": final_text[i:i+chunk_size]})
            yield _sse({"type": "assistant_message", "content": final_text})
            try:
                cart = view_cart(db, user)
                yield _sse({"type": "cart", "cart": cart})
            except Exception:
                pass
            yield _sse({"type": "done"})
            return

        fallback = "I ran out of tool steps while looking for a safe option. Please narrow your request or try again."
        yield _sse({"type": "assistant_message", "content": fallback})
        try:
            yield _sse({"type": "cart", "cart": view_cart(db, user)})
        except Exception:
            pass
        yield _sse({"type": "done"})
    except Exception as e:
        yield _sse({"type": "error", "message": str(e)})
