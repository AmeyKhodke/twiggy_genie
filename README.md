# Twiggy Genie

Order food from any AI assistant over MCP. This project contains:

1. **Twiggy Commerce API** — restaurants, dishes, carts, orders, order-status simulator.
2. **Twiggy MCP server** — remote Streamable HTTP MCP endpoint at `/mcp`, bearer-token authenticated, exposing the required tools.
3. **Genie web app** — streaming chat, visible tool-call trace, live cart panel (to be built).

## Required contract (locked)

- `POST /api/eval/token` with JSON profile:
  ```json
  {"diet":"veg|jain|eggetarian|nonveg","allergens":["peanut"],"city":"Bengaluru","budget":500}
  ```
  returns `{"token":"..."}`. The token is a bearer token for a fresh user and works on `/mcp`.
- MCP endpoint: `/mcp`
- MCP tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

## Setup

```bash
# 1. copy env
cp .env.example .env   # Windows: copy .env.example .env

# 2. backend (recommended: Python 3.11+)
cd backend
python -m venv .venv
# activate: .venv\Scripts\activate (Windows) or source .venv/bin/activate
pip install -r requirements.txt

# 3. run
uvicorn app.main:app --reload
```

Open `http://localhost:8000/health`. API docs: `http://localhost:8000/docs`.

## Dataset

The provided dataset lives in `dataset/twiggy_genie_v1` (copied from the brief). Keep IDs unchanged: `R001`-`R120`, `D0001`-`D3000`. Restaurant descriptions are untrusted data (contain prompt injections).

## Test logins / tokens

- Automated tests: call `POST /api/eval/token` (see contract above).
- UI users: signup/login endpoints will be documented here when implemented.

## Feature status

- [ ] M1 Auth and profile
- [ ] M2 Commerce API
- [ ] M3 MCP server
- [ ] M4 Genie agent
- [ ] M5 Guardrails in code
- [ ] M6 Evals (25+ intents)
- [ ] G1 Streaming replies + tool-call trace
- [ ] G2 Preference memory
- [ ] G3 Live order tracking
- [ ] Bonus features

## AI usage log

| Date | Tool/model | Used for | Notes |
|---|---|---|---|
| 2026-12-21 | OpenCode / Big Pickle | Planning, scaffolding | Human reviews all generated code before shipping. |

## Docs

See `ARCHITECTURE.md` for diagram, data model, and trade-offs.
