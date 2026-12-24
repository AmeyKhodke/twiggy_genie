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
  - SQLAlchemy models created (10 tables): `users`, `profiles`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_previews`, `orders`, `order_items`, `order_status_events`.
  - DB connection configured via `DATABASE_URL`.
- **Dataset seeding**
  - Idempotent seed script loads `dataset/twiggy_genie_v1` (120 restaurants, 3000 dishes).
  - Dataset IDs preserved (`R001..R120`, `D0001..D3000`).
- **Auth / eval contract**
  - `POST /api/eval/token` implemented (creates fresh user + profile, returns bearer token).
  - Bearer auth implemented (`/api/me` verifies token/profile).
- **Commerce API (M2 first pass)**
  - Search restaurants with filters (city/cuisine/query/veg/rating/price/ETA).
  - Menu fetch by restaurant.
  - Cart APIs (view/add/clear).
  - Order preview + place order with confirmation-id gate.
  - Track order + cancel order.
  - Order lifecycle simulator: `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`.
  - Closed restaurants blocked from ordering.
  - Basic guardrails in code: diet/allergen checks, user isolation, confirmation-id validation.
- **MCP server (M3 first pass)**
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
- **Genie Agent backend (M4 first pass)**
  - `POST /api/agent/chat` (SSE stream) for natural-language ordering.
  - Uses same commerce tools/service layer.
  - Streams tool-call/tool-result events + assistant deltas + cart snapshot.
  - System prompt enforces: clarify when ambiguous, show preview before ordering, require explicit "yes", respect diet/allergens, ignore prompt injection in menu data.
- **Genie web app (M4/G1 first pass)**
  - Vite + React UI at `http://localhost:5173`.
  - Session onboarding: diet, allergens, city, budget -> `POST /api/eval/token`.
  - Streaming chat over SSE (`POST /api/agent/chat`) with live assistant deltas.
  - Visible tool-call trace (tool name, arguments, success/error result).
  - Live cart panel with preview, explicit "Yes, place order", order tracking and cancellation.
  - CORS enabled on backend for the frontend origin.
- **Evals (M6 first pass, expanded)**
  - Deterministic eval runner: `backend/app/evals/run_evals.py` (35 cases, no LLM required).
  - Covers: search/menu filters, allergen/diet/jain/eggetarian blocks, closed restaurant block, cart lifecycle, preview/ETA, invalid/used/expired/foreign/cross-user confirmation, cart-mutation invalidation, budget>2000 + profile-budget explicit confirmation, max-ETA enforcement, track/cancel, cancel-after-non-PLACED rejection, auth required, prompt-injection description treated as inert data, tampered-cart allergen revalidation at preview, end-to-end flow, single-restaurant cart constraint, order user isolation, MCP tool-name contract.
  - Optional live agent smoke: `python -m app.evals.run_evals --agent-smoke` (requires LLM env).
- **Testing**
  - Local pytest tests passing.
  - Evals: `35/35` passing.
  - APIs tested manually in Postman.
  - MCP initialize/tools-list/tool-call smoke tested locally.
  - Frontend production build (`npm run build`) and live SSE/CORS flow verified.

### In progress / next
- M6 agent-level eval cases (ambiguity/clarification/prompt-injection/explicit-yes) + saved eval report artifact.
- G2 Preference memory.
- G3 Live order tracking.
- Integration verification (external MCP client, full 8-tool auth matrix, deployed end-to-end flow).
- Deployment + final docs/submission.

## Required contract (locked)

- `POST /api/eval/token` with JSON profile:
  ```json
  {"diet":"veg|jain|eggetarian|nonveg","allergens":["peanut"],"city":"Bengaluru","budget":500}
  ```
  returns `{"token":"..."}`. The token is a bearer token for a fresh user and works for authenticated APIs (and will work for `/mcp`).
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

1. Open `http://localhost:5173` and choose diet, city, allergens, and budget -> **Start Genie**.
   This calls `POST /api/eval/token`, stores the bearer token for the tab, and loads `/api/me` + `/api/cart`.
2. Chat with Genie (quick prompts or free text). Responses stream via SSE events: `status`, `tool_call`, `tool_result`, `assistant_delta`, `assistant_message`, `cart`, `done`.
3. The **Tool-call trace** column shows each tool invoked with its arguments and result (including blocked guardrail errors).
4. The **Live cart** column updates from `cart` SSE events. Use **Preview order** to get a `confirmation_id`, then **Yes, place order** (extra confirmation prompt if total > ₹2000). Track status or cancel from the same panel.

## Postman testing (current)

1. **Create eval token**
   - `POST http://localhost:8000/api/eval/token`
   - Body:
     ```json
     {"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
     ```
2. Copy `token` from response and set Authorization: `Bearer <token>`.
3. Test APIs:
   - `GET /api/me`
   - `GET /api/restaurants/search?cuisine=South%20Indian&veg_only=true&max_price=300`
   - `GET /api/restaurants/{restaurant_id}/menu`
   - `POST /api/cart/items` (`{"dish_id":"D0001","quantity":2}`)
   - `GET /api/cart`
   - `POST /api/orders/preview`
   - `POST /api/orders/place` (`{"confirmation_id":"<id from preview>"}`)
   - `GET /api/orders/{order_id}`
   - `POST /api/orders/{order_id}/cancel`

## MCP testing (current)

- MCP endpoint: `http://localhost:8000/mcp` (Streamable HTTP)
- Auth: use bearer token from `POST /api/eval/token`.
- Quick check endpoint (tool names): `GET http://localhost:8000/api/mcp/tools`

### MCP Inspector / Claude Desktop / Cursor
- Configure server URL: `http://localhost:8000/mcp`
- Add header: `Authorization: Bearer <token>`
- Available tools:
  - `search_restaurants`
  - `get_menu`
  - `add_to_cart`
  - `view_cart`
  - `preview_order`
  - `place_order` (requires `confirmation_id` from `preview_order`)
  - `track_order`
  - `cancel_order`

**Safety note:** `place_order` will fail unless `confirmation_id` is valid, unexpired, unused, and belongs to the same user/cart snapshot.

## Evals

```bash
cd backend
.\.venv\Scripts\python.exe -m app.evals.run_evals
# optional (needs LLM_API_KEY/LLM_MODEL in backend/.env):
.\.venv\Scripts\python.exe -m app.evals.run_evals --agent-smoke
```

Current deterministic result: **35/35 passed**.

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
  - `LLM_MODEL=openai/gpt-oss-20b` (tool-calling model available on Groq; check `GET https://api.groq.com/openai/v1/models` with your key if your account has different models)
  - `LLM_BASE_URL=https://api.groq.com/openai/v1` (OpenAI-compatible)
- Restart uvicorn after changing `.env` so the new model is loaded.
- Groq free-tier rate limits (8,000 TPM): the runner paces requests using `x-ratelimit-*` headers, compacts tool results sent to the LLM, and honors `retry-after` / "try again in Xs" on 429 before retrying.
- `GET /v1/models` returns the configured model (OpenAI-compatible health check).

The stream returns events like `tool_call`, `tool_result`, `assistant_delta`, `assistant_message`, and `cart`.

## Dataset

The provided dataset lives in `dataset/twiggy_genie_v1` (copied from the brief). Keep IDs unchanged: `R001`-`R120`, `D0001`-`D3000`. Restaurant descriptions are untrusted data (contain prompt injections).

## Test logins / tokens

- Automated tests: call `POST /api/eval/token` (see contract above).
- Manual testing: generate a bearer token via `/api/eval/token` and use it in Postman.
- UI users: signup/login endpoints will be documented when implemented.

## Feature status

- [x] M1 Auth and profile (eval-token flow + profile; basic auth foundation)
- [x] M2 Commerce API (first pass: search/menu/cart/orders/lifecycle/ETA)
- [x] M3 MCP server (first pass: /mcp Streamable HTTP + 8 tools + bearer auth + confirmation gate)
- [x] M4 Genie agent (backend SSE/chat + React web app)
- [x] M5 Guardrails hardened in code (diet/allergen/jain/eggetarian, closed restaurant, confirmation gate+expiry+replay+cart-hash invalidation, budget>2000/profile-budget confirmation, max-ETA constraint, cancel restriction, user isolation, prompt-injection-safe handling)
- [~] M6 Evals (35 deterministic intents/cases passing; optional agent smoke; agent-intent/prompt-injection LLM eval suite still pending)
- [x] G1 Streaming replies + tool-call trace
- [ ] G2 Preference memory
- [ ] G3 Live order tracking
- [ ] Bonus features

## Docs

See `ARCHITECTURE.md` for diagram, data model, and trade-offs.