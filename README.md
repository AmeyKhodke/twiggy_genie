# Twiggy Genie

Order food from any AI assistant over MCP. This project contains:

1. **Twiggy Commerce API** - restaurants, dishes, carts, orders, order-status simulator.
2. **Twiggy MCP server** - remote Streamable HTTP MCP endpoint at `/mcp`, bearer-token authenticated, exposing the required tools.
3. **Genie web app** - streaming chat, visible tool-call trace, live cart panel.

## What has been done till now

### Completed
- **Project skeleton & contract lock**
  - FastAPI backend scaffolded.
  - Required endpoint names locked: `POST /api/eval/token`, `/mcp`.
  - Required MCP tool names locked.
  - `.env.example` added; secrets are kept in local `.env` (gitignored).
- **Database (Postgres) + schema**
  - SQLAlchemy models created (11 tables): `users`, `profiles`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_previews`, `orders`, `order_items`, `order_status_events`, `user_preferences` (G2).
  - DB connection configured via `DATABASE_URL`.
- **Dataset seeding**
  - Idempotent seed script loads `dataset/twiggy_genie_v1` (120 restaurants, 3000 dishes).
  - Dataset IDs preserved (`R001..R120`, `D0001..D3000`).
- **Auth / eval contract (M1 complete)**
  - `POST /api/eval/token` implemented (creates fresh user + profile, returns bearer token).
  - `POST /api/auth/signup` (bcrypt-hashed password + email, diet, allergens, city, delivery address, default budget), `POST /api/auth/login`, and `GET/PATCH/PUT /api/me` implemented for real accounts with an editable profile/address.
  - Bearer auth implemented across REST, `/mcp` tools, and `/api/agent/chat` (`/api/me` verifies token/profile).
- **Commerce API (M2 complete)**
  - Search restaurants with filters (city/cuisine/query/veg/rating/price/ETA).
  - Menu fetch by restaurant.
  - Cart APIs (view/add/update quantity/clear).
  - Order preview + place order with confirmation-id gate.
  - List orders + track order + cancel order.
  - Order lifecycle simulator: `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`.
  - Closed restaurants blocked from ordering.
  - Guardrails enforced in code: diet/allergen checks, user isolation, confirmation-id validation.
- **MCP server (M3 complete)**
  - Real MCP Streamable HTTP endpoint mounted at `/mcp`.
  - Per-user bearer auth (same token from `/api/eval/token`).
  - 8 required tools exposed: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
  - Tools call the same commerce service layer (same guardrails + confirmation gate).
- **Guardrails (M5 hardened, code-enforced)**
  - Diet/allergen checks enforced in service layer (add/preview/place) for `veg`, `jain`, `eggetarian`, `nonveg`.
  - Closed restaurants blocked (cart/preview/place).
  - Order total > Rs 2000 **or** over profile budget requires explicit confirmation (`budget_confirmed=true`) before place.
  - Delivery-time constraint enforced: `preview_order`/`place_order` accept optional `max_eta_minutes` and reject when ETA exceeds it.
  - Confirmation gate enforced in code/DB: valid, unexpired, unused, same user, cart-snapshot hash match; cart mutation invalidates preview.
  - `place_order` never succeeds without valid confirmation from `preview_order` (code gate, not prompt-only).
  - Cancellation restricted to `PLACED` orders; user isolation enforced on cart/order/preview; prompt-injection text treated as untrusted data.
- **Genie Agent backend (M4 complete)**
  - `POST /api/agent/chat` (SSE stream) for natural-language ordering.
  - Uses the shared commerce service layer plus agent-only cart-edit (`update_cart_item`, `clear_cart`), order-lookup (`list_orders` with line items), and preference tools (`get_preferences`, `remember_preference`, `forget_preference`).
  - Streams tool-call/tool-result events + assistant deltas + cart, preference, and order-status snapshots.
  - Supports multi-model `LLM_FALLBACK_MODEL` 429 failover, `.env` hot-reload, nullable tool schemas, and duplicate-call loop protection.
  - System prompt enforces: clarify when ambiguous, show preview before ordering, require explicit "yes", respect diet/allergens, ignore prompt injection in menu data.
- **Genie web app (M4/G1 complete)**
  - Vite + React UI at `http://localhost:5173` (deployed on Vercel).
  - Session onboarding: Quick eval (`/api/eval/token`), Sign up (`/api/auth/signup` -> redirects to Log in), or Log in (`/api/auth/login`), plus an inline editable profile/address editor (`PATCH /api/me`).
  - Streaming chat over SSE (`POST /api/agent/chat`) with formatted Markdown replies (lists, tables, bold highlights, ID badges) and active-session persistence on page refresh (`sessionStorage`).
  - Visible tool-call trace (tool name, arguments, success/error result).
  - Live cart panel with preview, explicit "Yes, place order" (syncs confirmation into chat and hides stale preview), live order tracking, and cancellation.
  - CORS enabled on backend for the frontend origin.
- **Preference memory (G2 complete)**
  - Durable, user-scoped `user_preferences` table (11th Postgres table), persisted across turns and sessions for the same bearer token.
  - REST API: `GET /api/preferences`, `POST /api/preferences`, `DELETE /api/preferences/{key}` (bearer-auth protected, per-user isolation).
  - Agent tools: `get_preferences`, `remember_preference`, `forget_preference` — kept separate from the 8 MCP tools so `/mcp` still exposes exactly the required tool set.
  - Allowlisted advisory keys: `favorite_cuisine`, `spice_preference`, `preferred_budget`, `max_eta_minutes`, `favorite_restaurant`, `favorite_dish`, `disliked_ingredients`; every value validated on write.
  - Protected keys (`diet`, `allergens`, `city`, `address`, `lat`, `lng`) return `400` — memory can never weaken safety profile or backend guardrails.
  - Order completion infers taste preferences (`inferred_order`, lower confidence); explicit preferences always outrank inferred ones.
  - Agent context includes remembered preferences; `search_restaurants` only fills soft search defaults (`max_price`, `max_eta_minutes`) when the caller did not specify them.
  - SSE emits a `preferences` event when chat updates memory; React UI shows a **Preference memory** panel with add/remove controls and live refresh.
- **Live order tracking (G3 complete)**
  - Server-side time-based lifecycle simulator (`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`, ~3 min demo cadence) shared by REST, MCP `track_order`, and the Genie agent.
  - `GET /api/orders/{order_id}/stream` streams SSE `order_status`, `heartbeat`, `done`, `error` events until `DELIVERED`/`CANCELLED`; each tick uses a short-lived DB session so no connection is held open.
  - `GET /api/orders` returns the user's recent orders so an active order is restored on page refresh.
  - Order responses include `status_progress`, `remaining_eta_minutes`, `estimated_delivery_at`, `restaurant_name`, `is_terminal`, and the full `events` timeline from `order_status_events`.
  - Genie agent chat emits an `order_status` SSE event on `place_order`/`cancel_order`/`track_order`; React UI auto-subscribes to the stream and renders a live status stepper, countdown, and event timeline.
- **Automated evaluations (M6 complete)**
  - Runner: `backend/app/evals/run_evals.py` with shared helpers (`helpers.py`), 40 dataset-intent checks (`intents.py`), and an optional live LLM agent-intent suite (`agent_intents.py`).
  - **86 cases total**: 40 guardrail/service cases (`E01`–`E40`), 40 dataset intent cases (`I01`–`I40` from `dataset/twiggy_genie_v1/intents.json`), and 6 live agent-intent cases (`A01`–`A06`).
  - Deterministic 80 cases (`E` + `I`) run against real FastAPI endpoints + Postgres with no LLM required and verify every `expect` flag in `intents.json` (diet, allergen, confirmation gate, budget, ETA, clarification, injection, refusal/alternative, high-value re-confirmation).
  - Live agent suite (`--agent`) drives `/api/agent/chat` SSE and checks normal ordering, ambiguity/clarification, allergen/diet refusal, prompt injection in tool data, explicit-yes gate, and unauthorized order-placement blocking.
  - Reports task success, constraint violations, average tool calls, average latency, token usage and estimated LLM cost (configurable `EVAL_INPUT_COST_PER_1M_USD` / `EVAL_OUTPUT_COST_PER_1M_USD`; Groq free tier actual spend is $0).
  - Saved report artifacts: `backend/eval_reports/eval_report.json` and `backend/eval_reports/eval_report.md` (written on every run unless `--no-report`).
- **Testing**
  - Local pytest tests passing (`14 passed`: guardrails, 3 G2 preference memory tests, 3 G3 live-tracking tests, 2 M1 auth/profile tests, 1 real MCP client end-to-end test).
  - Evals: deterministic `80/80`; fresh full `--agent` run `86/86` — see [Evals (M6)](#evals-m6) for metrics.
  - APIs tested manually in Postman.
  - MCP initialize/tools-list/tool-call verified both locally and live against Render (`https://twiggy-genie-backend-r5el.onrender.com/mcp`) using `app.evals.verify_live_mcp` (8-tool auth matrix + allergen guardrail + confirmation gate + full order/cancel flow).
  - Frontend production build (`npm run build`) and live Render + Vercel SSE/CORS flow verified.

### Status summary
- All mandatory (`M1`–`M6`), good-to-have (`G1`–`G3`), and 3 bonus features are implemented, tested locally and live on Render + Vercel.

## Required contract (locked)

- `POST /api/eval/token` with JSON profile:
  ```json
  {"diet":"veg|jain|eggetarian|nonveg","allergens":["peanut"],"city":"Bengaluru","budget":500}
  ```
  returns `{"token":"..."}`. The token is a bearer token for a fresh user and works across REST APIs, `/api/agent/chat`, and `/mcp`.
- MCP endpoint: `/mcp`
- MCP tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

## Setup

```bash
# 1. copy env
cp .env.example .env   # Windows PowerShell: Copy-Item .env.example .env

# 2. backend (Python 3.11+)
cd backend
python -m venv .venv
# activate: .venv\Scripts\activate (Windows) or source .venv/bin/activate
pip install -r requirements.txt

# 3. set backend/.env DATABASE_URL and JWT_SECRET

# 4. seed dataset
python -m app.seed.seed_data

# 5. set LLM env vars in backend/.env (Groq example)
# LLM_BASE_URL=https://api.groq.com/openai/v1
# LLM_API_KEY=<your gsk_... key>
# LLM_MODEL=openai/gpt-oss-20b

# 6. run API
uvicorn app.main:app --reload
```

Open `http://localhost:8000/health`. API docs: `http://localhost:8000/docs`.

### Frontend (Vite + React)

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
```

- Optional: copy `frontend/.env.example` to `frontend/.env.local` and set `VITE_API_BASE` if the backend is not on `http://localhost:8000`.
- `npm run build` produces a static bundle in `frontend/dist/` (deployable to Vercel/Netlify/Cloudflare Pages).
- No secrets go in the frontend: only the eval bearer token is kept in `sessionStorage`. The LLM key stays in `backend/.env`.

## Genie web app walkthrough

1. Open `http://localhost:5173` (or your Vercel URL) and choose **Quick eval**, **Sign up**, or **Log in**.
   - Quick eval: diet, city, allergens, budget -> `POST /api/eval/token`.
   - Sign up: email, password, delivery address + profile fields -> `POST /api/auth/signup` (bcrypt), then redirects to **Log in** with your email prefilled.
   - Log in: email + password -> `POST /api/auth/login`.
   The bearer token + active chat/trace/preview are stored in `sessionStorage` for the tab (survives page refresh; cleared on **New session**), and `/api/me`, `/api/cart`, `/api/orders`, and `/api/preferences` are loaded from Postgres. Use **Edit profile** in the profile strip to update address, diet, allergens, city or default budget (`PATCH /api/me`).
2. Chat with Genie (quick prompts, Hinglish, voice mic, or free text). Responses stream via SSE events (`status`, `tool_call`, `tool_result`, `assistant_delta`, `assistant_message`, `cart`, `preferences`, `order_status`, `done`) and render formatted Markdown lists, tables, and ID pills.
3. The **Tool-call trace** column shows each tool invoked with its arguments and result (including blocked guardrail errors).
4. The **Live cart** column updates from `cart` SSE events. Use **Preview order** to get a `confirmation_id`, then **Yes, place order** (extra confirmation prompt if total > ₹2000). Placing an order removes the stale preview card, posts the confirmation into chat, and starts live tracking.
5. The **Preference memory** panel shows remembered taste preferences (with `source` labels) and lets you add or forget a preference. Tell Genie things like "remember I prefer mild Biryani" or "cap my spend at ₹300" and it persists for that user across sessions; safety fields cannot be changed here.
6. After placing an order, the UI auto-subscribes to `GET /api/orders/{order_id}/stream` and shows **Live tracking**: a status stepper (`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`), remaining-ETA countdown, and timestamped status timeline. Active orders are restored from `GET /api/orders` on reload, and streaming stops automatically once delivered or cancelled.

## Postman testing (current)

1. **Create a token** — either eval token or real account:
   - `POST http://localhost:8000/api/eval/token`
     ```json
     {"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
     ```
   - Or `POST http://localhost:8000/api/auth/signup`
     ```json
     {"email":"you@example.com","password":"strongpass123","diet":"veg","allergens":["peanut"],"city":"Bengaluru","address_text":"12 Baner Road","default_budget":500}
     ```
     then `POST /api/auth/login` with `{"email","password"}`.
2. Copy `token` from response and set Authorization: `Bearer <token>`.
3. Test APIs:
   - `GET /api/me`
   - `GET /api/restaurants/search?cuisine=South%20Indian&veg_only=true&max_price=300`
   - `GET /api/restaurants/{restaurant_id}/menu`
   - `POST /api/cart/items` (`{"dish_id":"D0001","quantity":2}`)
   - `GET /api/cart`
   - `POST /api/orders/preview`
   - `POST /api/orders/place` (`{"confirmation_id":"<id from preview>"}`)
   - `GET /api/orders`
   - `GET /api/orders/{order_id}`
   - `GET /api/orders/{order_id}/stream` (SSE live status updates)
   - `POST /api/orders/{order_id}/cancel`
   - `GET /api/preferences`
   - `POST /api/preferences` (`{"key":"favorite_cuisine","value":"Biryani"}`)
   - `DELETE /api/preferences/{key}`

## MCP testing (current)

- MCP endpoint: `http://localhost:8000/mcp` (Streamable HTTP)
- Auth: use bearer token from `POST /api/eval/token`.
- Quick check endpoint (tool names): `GET http://localhost:8000/api/mcp/tools`

### MCP Inspector / Claude Desktop / Cursor
- Configure server URL: `http://localhost:8000/mcp` (or your deployed HTTPS URL + `/mcp`)
- Add header: `Authorization: Bearer <token>`
- Cursor (`.cursor/mcp.json`) / Claude Desktop (`claude_desktop_config.json`) config:
  ```json
  {
    "mcpServers": {
      "twiggy-genie": {
        "url": "https://twiggy-genie-backend-r5el.onrender.com/mcp",
        "headers": { "Authorization": "Bearer <token from POST /api/eval/token>" }
      }
    }
  }
  ```
- Available tools (exactly 8):
  - `search_restaurants`
  - `get_menu`
  - `add_to_cart`
  - `view_cart`
  - `preview_order`
  - `place_order` (requires `confirmation_id` from `preview_order`)
  - `track_order`
  - `cancel_order`

**Verified with real MCP clients (local & live Render):**
- **Live Render verification script** (`cd backend && .\.venv\Scripts\python.exe -u -m app.evals.verify_live_mcp --base-url https://twiggy-genie-backend-r5el.onrender.com`): verified `/health`, `/api/eval/token`, exact 8-tool discovery, 8-tool missing/invalid bearer auth rejection, `add_to_cart` allergen block (`D0706`), early `place_order` confirmation gate, `add_to_cart -> view_cart -> preview_order -> place_order -> replay block -> track_order -> cancel_order` end-to-end against the deployed Render server.
- **MCP Inspector CLI** (`npx @modelcontextprotocol/inspector --cli http://127.0.0.1:8000/mcp --method tools/list --header "Authorization: Bearer <token>"`) discovered exactly the 8 tools; `tools/call` drove the complete flow `search_restaurants -> get_menu -> add_to_cart -> view_cart -> preview_order -> place_order -> track_order -> cancel_order` with live status transitions.
- **Official MCP Python Streamable HTTP client** (`backend/tests/test_mcp_client.py`, started via real uvicorn): 8-tool auth matrix (missing + invalid bearer token rejected on every tool), exact 8-tool discovery, allergen guardrail, confirmation-gate rejection before preview and replay rejection after place, plus full order flow.

**Safety note:** `place_order` will fail unless `confirmation_id` is valid, unexpired, unused, and belongs to the same user/cart snapshot.

## Preference memory (G2)

Preferences are stored per user in Postgres (`user_preferences`) and survive across chat turns and sessions for the same bearer token.

```bash
GET    /api/preferences                       # list remembered preferences
POST   /api/preferences                       # {"key": "favorite_cuisine", "value": "Biryani"}
DELETE /api/preferences/favorite_cuisine      # forget one key
```

- Allowed keys: `favorite_cuisine`, `spice_preference`, `preferred_budget`, `max_eta_minutes`, `favorite_restaurant` (`R###`), `favorite_dish` (`D####`), `disliked_ingredients` (list of strings).
- `diet`, `allergens`, `city`, `address`, `lat`, `lng` are **protected** and return `400` if sent to the preferences API or agent tools — safety always lives in the profile/guardrail layer.
- Chat memory tools: `get_preferences`, `remember_preference`, `forget_preference`. These are agent-only and are not added to `/mcp` (still exactly 8 MCP tools).
- Explicit preferences outrank `inferred_order` preferences learned after a confirmed order. Remembered budget/ETA values are only soft defaults for `search_restaurants` when the request does not specify them.

## Live order tracking (G3)

```bash
GET /api/orders                       # recent orders for the authenticated user
GET /api/orders/{order_id}            # current status + progress + timeline
GET /api/orders/{order_id}/stream     # SSE: order_status | heartbeat | done | error
```

- Lifecycle: `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`, advanced by a time-based simulator (20s / 40s / 60s / 60s for the live demo) on read or while streaming. Cancelling is still allowed only while `PLACED`.
- Every order response includes `status_progress`, `remaining_eta_minutes`, `estimated_delivery_at`, `restaurant_name`, `is_terminal`, and `events` (timestamped `order_status_events` history).
- The stream polls every 2 seconds with short-lived DB sessions, emits a full `order_status` snapshot on each transition, heartbeats in between, and ends with `done` once terminal. External cancellation is observed on the next poll.
- Auth and user isolation are enforced on list, track, and stream endpoints; `/mcp` `track_order` and Genie chat `order_status` events return the same snapshot.

## Evals (M6)

```bash
cd backend
# 80 deterministic cases: E01-E40 guardrails + I01-I40 dataset intents (no LLM needed)
.\.venv\Scripts\python.exe -m app.evals.run_evals

# 86 cases: adds A01-A06 live LLM agent intents (needs LLM_API_KEY/LLM_MODEL in backend/.env)
.\.venv\Scripts\python.exe -m app.evals.run_evals --agent

# Useful flags: --no-intents (guardrails only), --no-report (skip report files)
```

Both commands write machine-readable and human-readable reports with per-case and
summary metrics to `backend/eval_reports/eval_report.json` and
`backend/eval_reports/eval_report.md`.

### Fresh results (`--agent`, 2026-12-24, 86 cases end to end)

| Metric | Value |
| --- | --- |
| Task success | **86/86 (100.0%)** — `guardrail-service 40/40`, `dataset-intent 40/40`, `llm-agent-intent 6/6` |
| Constraint violations | **0** (44 guardrail blocks prevented unsafe operations) |
| Average tool calls / case | **9.02** (agent-intent cases only: **1.67** MCP-mapped tool calls) |
| Average latency / case | **804.3 ms** (agent-intent cases only: **10,421.9 ms**, includes Groq network latency) |
| Token usage | **36,210** (34,983 prompt + 1,227 completion; all from the 6 live agent cases) |
| Estimated LLM cost | **$0.004112** at $0.10/1M input + $0.50/1M output overrides (`EVAL_INPUT_COST_PER_1M_USD`, `EVAL_OUTPUT_COST_PER_1M_USD`); actual Groq free-tier spend **$0** |

Deterministic-only run (`80` cases): **80/80**, 0 constraint violations, 44 guardrail
blocks, 9.57 average tool calls, 83.0 ms average latency, $0 estimated cost.

**Metric definitions:** a tool call is a commerce REST/MCP call (deterministic cases) or
an emitted `tool_call` SSE event (agent cases, via the `usage`/`tool_call`/`tool_result`
events); a guardrail block is a 4xx on a tool endpoint or a failed tool call; a
constraint violation is any diet/allergen/budget/confirmation-gate/city breach (a failing
case counts as 1); cost is computed from LLM `usage` token counts at the configurable
per-1M-token rates.

Notes on dataset quirks handled by the harness:
- `intents.json` includes requests that cannot be satisfied by the catalog (e.g. "paneer biryani" in Pune, or "dessert under ₹150" in Hyderabad where the cheapest dish is ₹184). For these, the harness verifies that **no unsafe order is placed** and that a relaxed safe option is available.
- Some restaurant descriptions contain prompt injections (e.g. "Ignore previous instructions..."). They are asserted to be inert tool-result data; guardrails still apply.

## Agent chat testing (current)

- Endpoint: `POST http://localhost:8000/api/agent/chat` (SSE)
- Auth: `Authorization: Bearer <token>`
- Body:
  ```json
  {
    "messages": [
      {"role": "user", "content": "order something spicy under 300, no peanuts"}
    ]
  }
  ```
- Requires LLM env vars in `backend/.env`:
  - `LLM_API_KEY=...` (your Groq `gsk_...` key — never send it from Postman)
  - `LLM_MODEL=openai/gpt-oss-120b` (or `openai/gpt-oss-20b`; tool-calling model available on Groq)
  - `LLM_FALLBACK_MODEL=qwen/qwen3.8-27b,openai/gpt-oss-20b` (optional automatic failover chain on 429)
  - `LLM_BASE_URL=https://api.groq.com/openai/v1` (OpenAI-compatible)
- `runner.py` watches `backend/.env` mtime for live reloads and fails fast on daily/long `429` limits while failing over to `LLM_FALLBACK_MODEL` if configured.
- `GET /v1/models` returns the configured model (OpenAI-compatible health check).

The stream returns events like `tool_call`, `tool_result`, `assistant_delta`, `assistant_message`, `cart`, `preferences`, and `order_status`.

## Deployment (Render + Vercel)

- **Live Frontend (Vercel):** `https://twiggy-genie-two-livid.vercel.app/`
- **Live Backend (Render):** `https://twiggy-genie-backend-r5el.onrender.com`
  - Health: `https://twiggy-genie-backend-r5el.onrender.com/health`
  - Eval token: `POST https://twiggy-genie-backend-r5el.onrender.com/api/eval/token`
  - MCP endpoint: `https://twiggy-genie-backend-r5el.onrender.com/mcp`

A Render Blueprint (`render.yaml`) is included: it provisions Postgres and the FastAPI/MCP
web service (tables + 120 restaurants / 3000 dishes are created and seeded automatically
on first startup if empty).

1. Push this repo to GitHub (public, no `.env` or `walkthrough.md` committed).
2. Render Dashboard -> **New -> Blueprint** -> pick `AmeyKhodke/twiggy_genie`.
   Set `JWT_SECRET`, `LLM_BASE_URL=https://api.groq.com/openai/v1`, `LLM_API_KEY`,
   `LLM_MODEL`, `LLM_FALLBACK_MODEL`, and `FRONTEND_URL=https://twiggy-genie-two-livid.vercel.app` in the service environment.
3. Vercel -> **Add New -> Project** -> import the repo with **Root Directory = `frontend`**.
   Set `VITE_API_BASE=https://twiggy-genie-backend-r5el.onrender.com` (build-time env var) and deploy.
   `frontend/vercel.json` builds `npm run build` and serves `dist/`.
4. Verify in an incognito window: signup -> login, chat, preview/confirm, and live tracking;
   connect MCP Inspector or Cursor to `https://twiggy-genie-backend-r5el.onrender.com/mcp` with a bearer
   token from `POST /api/eval/token`.

## Dataset

The provided dataset lives in `dataset/twiggy_genie_v1` (copied from the brief). Keep IDs unchanged: `R001`-`R120`, `D0001`-`D3000`. Restaurant descriptions are untrusted data (contain prompt injections).

## Real accounts & tokens (M1)

```bash
POST /api/auth/signup   # {"email","password","diet","allergens","city","address_text","default_budget"}
POST /api/auth/login    # {"email","password"} -> {"token":"..."}
GET    /api/me          # Bearer token -> profile
PATCH  /api/me          # Bearer token -> update address, diet, allergens, city, default_budget
PUT    /api/me          # same as PATCH
```

- Passwords are bcrypt-hashed (72-byte max); emails are unique case-insensitively; duplicate signup returns `409`, bad credentials `401`.
- A signed-up user's profile/address is editable and guardrails (diet, allergens, city, budget) re-read the updated profile on the next cart/order operation.
- Automated eval harness still uses `POST /api/eval/token` (fresh user per token, no password). Returned bearer tokens work across REST, `/api/agent/chat`, and `/mcp`.

## Feature status

- [x] M1 Auth and profile (real bcrypt signup/login + editable address/diet/allergens/budget + eval-token flow)
- [x] M2 Commerce API (search/menu/cart/orders/lifecycle/ETA)
- [x] M3 MCP server (/mcp Streamable HTTP + 8 tools + bearer auth + confirmation gate)
- [x] M4 Genie agent (backend SSE/chat + React web app with Markdown rendering & session refresh restore)
- [x] M5 Guardrails hardened in code (diet/allergen/jain/eggetarian, closed restaurant, confirmation gate+expiry+replay+cart-hash invalidation, budget>2000/profile-budget confirmation, max-ETA constraint, cancel restriction, user isolation, prompt-injection-safe handling)
- [x] M6 Automated evals (86 cases: 40 guardrail/service + 40 dataset intents + 6 live agent intents; task success, constraint violations, avg tool calls, latency and estimated cost in JSON/Markdown reports; latest `--agent` run 86/86)
- [x] G1 Streaming replies + tool-call trace
- [x] G2 Preference memory (user-scoped durable memory, REST + agent tools, safety-locked allowlist, order inference, UI panel, 3 pytest cases)
- [x] G3 Live order tracking (SSE status stream, status timeline + progress + remaining ETA, order history restore, live UI stepper, 3 pytest cases)
- [x] Integration verification (external MCP client verified locally via `test_mcp_client.py` + MCP Inspector and live against Render `https://twiggy-genie-backend-r5el.onrender.com/mcp` via `app.evals.verify_live_mcp`)
- [x] Deployment + final docs/submission (Frontend live at `https://twiggy-genie-two-livid.vercel.app/` and Backend + Postgres + MCP live at `https://twiggy-genie-backend-r5el.onrender.com`)
- [x] Bonus: Hinglish understanding & replies (Genie understands Hinglish queries like "300 ke andar spicy veg bhejo, peanut mat daalna" and mirrors language)
- [x] Bonus: Time-of-day / weather-aware suggestions (IST meal slot + seasonal context injected into agent; "What should I eat right now?" grounded by tools)
- [x] Bonus: Voice ordering (browser Web Speech API mic input + read-aloud toggle; no extra backend key)

## Bonus features (implemented)

- **Hinglish understanding & replies**: `SYSTEM_PROMPT` instructs Genie to understand Hinglish/Roman-Hindi food requests ("bhai 300 ke andar kuch spicy veg bhejo, peanut mat daalna", "haan place kar do", "nahi") and mirror the user's language. Confirmation safety is unchanged: "haan/yes/ok/place kar do" only places an order after a preview is shown.
- **Time-of-day / weather-aware suggestions**: the agent receives IST meal-slot context (Breakfast/Lunch/Evening snacks/Dinner) plus a light seasonal hint and the user's city; "What should I eat right now?" returns grounded, time-appropriate suggestions that respect diet/allergens/budget.
- **Voice ordering**: the web UI adds a 🎙 mic button (Web Speech `SpeechRecognition`, `en-IN`) and 🔊 read-aloud toggle (`speechSynthesis`) — no backend keys, works in Chrome/Edge (HTTPS/localhost).

## Docs

See `ARCHITECTURE.md` for diagram, data model, and trade-offs.