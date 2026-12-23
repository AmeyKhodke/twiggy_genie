# Twiggy Genie

Order food from any AI assistant over MCP. This project contains:

1. **Twiggy Commerce API** - restaurants, dishes, carts, orders, order-status simulator.
2. **Twiggy MCP server** - remote Streamable HTTP MCP endpoint at `/mcp`, bearer-token authenticated, exposing the required tools.
3. **Genie web app** - streaming chat, visible tool-call trace, live cart panel (to be built).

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
- **Guardrails (M5 hardening started)**
  - Diet/allergen checks enforced in service layer (add/preview/place).
  - Closed restaurants blocked.
  - Order total > ₹2000 requires explicit budget confirmation (`budget_confirmed=true`) before place.
- **Genie Agent backend (M4 first pass)**
  - `POST /api/agent/chat` (SSE stream) for natural-language ordering.
  - Uses same commerce tools/service layer.
  - Streams tool-call/tool-result events + assistant deltas + cart snapshot.
  - System prompt enforces: clarify when ambiguous, show preview before ordering, require explicit "yes", respect diet/allergens, ignore prompt injection in menu data.
- **Testing**
  - Local pytest tests passing.
  - APIs tested manually in Postman.
  - MCP initialize/tools-list/tool-call smoke tested locally.

### In progress / next
- Genie chat UI frontend (M4/G1).
- Full guardrails hardening (M5) and eval script (M6).
- Deployment + final docs polish.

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

# 5. run API
uvicorn app.main:app --reload
```

Open `http://localhost:8000/health`. API docs: `http://localhost:8000/docs`.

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
  - `LLM_API_KEY=...`
  - `LLM_MODEL=...` (tool-calling capable model)
  - `LLM_BASE_URL=...` (OpenAI-compatible; e.g. OpenAI/Groq/OpenRouter base URL)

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
- [~] M4 Genie agent (backend SSE/chat endpoint done; frontend UI pending)
- [~] M5 Guardrails in code (diet/allergen/closed/confirmation/budget>2000 enforced; more hardening pending)
- [ ] M6 Evals (25+ intents)
- [ ] G1 Streaming replies + tool-call trace
- [ ] G2 Preference memory
- [ ] G3 Live order tracking
- [ ] Bonus features

## Docs

See `ARCHITECTURE.md` for diagram, data model, and trade-offs.
