from __future__ import annotations

import json
import os
from typing import Any, Iterator

import httpx
from sqlalchemy.orm import Session

from app.agent.prompts import SYSTEM_PROMPT
from app.agent.tools import TOOL_DEFINITIONS, execute_tool
from app.models import Profile, User
from app.services.commerce_service import view_cart

MAX_STEPS = 8


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def _llm_config() -> dict[str, str | None]:
    return {
        "api_key": os.getenv("LLM_API_KEY"),
        "model": os.getenv("LLM_MODEL"),
        "base_url": os.getenv("LLM_BASE_URL"),
    }


def _profile_context(db: Session, user: User) -> str:
    profile = db.get(Profile, user.id)
    if not profile:
        return "User profile: unknown."
    return (
        "User profile (enforce strictly): "
        f"diet={profile.diet}, allergens={profile.allergens or []}, city={profile.city}, "
        f"default_budget={profile.default_budget}, address_lat={profile.lat}, address_lng={profile.lng}. "
        "Do not expose internal IDs unnecessarily except when needed for tool calls."
    )


def _chat_completion(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
    cfg = _llm_config()
    if not cfg["api_key"] or not cfg["model"]:
        raise RuntimeError("LLM is not configured. Set LLM_API_KEY and LLM_MODEL in backend/.env.")

    url = str(cfg["base_url"]).rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
    payload = {
        "model": cfg["model"],
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": 0.2,
    }
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"LLM error {resp.status_code}: {resp.text[:500]}")
        return resp.json()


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
    ]
    # include only user/assistant text messages from client
    for m in messages:
        role = m.get("role")
        content = m.get("content")
        if role in {"user", "assistant"} and isinstance(content, str):
            llm_messages.append({"role": role, "content": content})

    yield _sse({"type": "status", "message": "Thinking..."})

    try:
        for _ in range(MAX_STEPS):
            completion = _chat_completion(llm_messages, TOOL_DEFINITIONS)
            choice = completion["choices"][0]["message"]
            tool_calls = choice.get("tool_calls") or []
            content = choice.get("content")

            if tool_calls:
                # append assistant message with tool calls
                llm_messages.append({
                    "role": "assistant",
                    "content": content,
                    "tool_calls": tool_calls,
                })
                for tc in tool_calls:
                    name = tc["function"]["name"]
                    raw_args = tc["function"].get("arguments") or "{}"
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                    except json.JSONDecodeError:
                        args = {}
                    yield _sse({"type": "tool_call", "name": name, "arguments": args})
                    try:
                        result = execute_tool(db, user, name, args)
                        yield _sse({"type": "tool_result", "name": name, "ok": True, "result": result})
                        llm_messages.append({
                            "role": "tool",
                            "tool_call_id": tc.get("id"),
                            "name": name,
                            "content": json.dumps(result, ensure_ascii=False, default=str),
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

                # after tools, also emit current cart snapshot for UI panel
                try:
                    cart = view_cart(db, user)
                    yield _sse({"type": "cart", "cart": cart})
                except Exception:
                    pass
                continue

            # final assistant message
            final_text = content or ""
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

        yield _sse({"type": "error", "message": "Agent stopped after max tool steps."})
    except Exception as e:
        yield _sse({"type": "error", "message": str(e)})
