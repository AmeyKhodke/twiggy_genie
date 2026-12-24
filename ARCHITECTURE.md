# Architecture

## Diagram (implemented)

```text
User / AI Assistant (Claude Desktop, Cursor, MCP Inspector)
        |  Bearer token (POST /api/eval/token or POST /api/auth/signup|login)
        v
FastAPI backend (app/main.py)
  /api/auth/signup  /api/auth/login  /api/eval/token  GET|PATCH|PUT /api/me
  /api/restaurants/*  /api/cart/*  /api/orders/*  /api/preferences
  /api/agent/chat (SSE)             /mcp (Streamable HTTP MCP server, 8 tools)
        |
        v
Business layer (app/services/commerce_service.py — guardrails live here)
  - diet/allergen/jain/eggetarian enforcement (add_to_cart, preview, place)
  - profile budget + >Rs 2000 reconfirmation (budget_confirmed)
  - closed-restaurant rules, single-restaurant cart, user isolation
  - confirmation-id gate (preview -> place): user + cart hash + total + expiry + single-use
  - max_eta_minutes constraint (preview/place)
  - time-based order status simulator (shared by REST, MCP, SSE, agent)
  - preference allowlist (safety fields protected); untrusted catalog text stays data
        |
        v
Postgres (11 tables):
  users, profiles, restaurants, dishes, carts, cart_items,
  order_previews, orders, order_items, order_status_events, user_preferences
        ^
        |
Genie web app (Vite/React) -> auth/onboarding, streaming chat, tool-call trace,
  live cart, preference memory panel, G3 live order tracking (SSE)
```

## Data model (implemented, 11 Postgres tables)

- `users`: `id` (UUID), `email` (case-insensitive unique, nullable for eval users), `password_hash` (bcrypt), `is_eval_user`, `created_at`
- `profiles`: `user_id` PK/FK, `city`, `address_text`, `lat`/`lng`, `diet` (`veg|jain|eggetarian|nonveg`), `allergens[]`, `default_budget`
- `restaurants`: `id` (`R001`..`R120`), name, city, cuisine, description, lat, lng, rating, open_hours, `is_open`, price_band
- `dishes`: `id` (`D0001`..`D3000`), restaurant_id, name, veg_type, jain_friendly, spice_level, allergens[], price, prep_minutes, rating
- `carts` / `cart_items`: user-owned, single-restaurant constraint
- `order_previews`: `confirmation_id`, `user_id`, `cart_snapshot_hash`, `total`, `expires_at`, `consumed_at`, `status`
- `orders` / `order_items` / `order_status_events`: lifecycle `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED` (or `CANCELLED`), timestamped event timeline
- `user_preferences` (G2): `user_id`, `key`, `value` (JSONB), `source` (`explicit|inferred_order`), `confidence`, `updated_at`

## Request flows

- **Auth (M1)**: `POST /api/auth/signup` validates email/city/profile and hashes password with bcrypt -> JWT bearer token; `POST /api/auth/login` verifies hash -> JWT; `GET/PATCH/PUT /api/me` reads/updates address, diet, allergens, city, budget (coordinates follow city unless explicit). `POST /api/eval/token` remains the zero-password automated harness contract.
- **Ordering (REST, MCP, agent)**: all three paths call `commerce_service` functions. `search_restaurants` / `get_menu` -> `add_to_cart` -> `view_cart` -> `preview_order` (issues `confirmation_id`) -> `place_order` (requires valid confirmation) -> `track_order` / `cancel_order`.
- **Agent (M4/G1)**: `POST /api/agent/chat` streams SSE events (`status`, `tool_call`, `tool_result`, `cart`, `preferences`, `order_status`, `usage`, `assistant_delta`, `assistant_message`, `done`) using OpenAI-compatible tool calling over Groq. Preference tools are agent-only so `/mcp` exposes exactly the 8 required tools.
- **Live tracking (G3)**: `_advance_order_status_if_due` drives status transitions from elapsed time on any read; `GET /api/orders/{id}/stream` polls with short-lived DB sessions and emits `order_status`/`heartbeat`/`done` until terminal.
- **Evals (M6)**: `python -m app.evals.run_evals [--agent]` runs 40 guardrail/service cases + 40 dataset intents + 6 live LLM agent intents, measuring task success, constraint violations, tool calls, latency, tokens and estimated cost.

## Trade-offs / decisions

- **Python/FastAPI** chosen because the developer already ships in it; stack carries no extra scoring weight in the brief.
- **Confirmation id lives in code/DB** so `place_order` cannot be forced by prompt or tool arguments; it is bound to user + cart snapshot + total + expiry + single-use.
- **Guardrails below the LLM**: APIs/MCP tools enforce diet/allergen/budget/closed-restaurant rules even if the agent asks incorrectly.
- **Preference memory is advisory only** (G2): allowlisted keys; `diet`, `allergens`, `city`, `address`, `lat`, `lng` are rejected with `400`, so memory cannot weaken safety.
- **Catalog text is data**: injection strings in `description` are never passed as instructions.
- **ETA**: `prep_minutes` + distance-based travel (Haversine, 25 km/h) from restaurant lat/lng to user lat/lng. Eval users only supply city, so deterministic city-center coordinates are used.
- **Stateless HTTP MCP**: `FastMCP(stateless_http=True, json_response=True)` mounted at `/mcp`, so every request re-authenticates the bearer token and no sticky session is required behind a load balancer.
