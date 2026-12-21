# Architecture

## Diagram (initial)

```text
User / AI Assistant (Claude, Cursor, MCP Inspector)
        |  Bearer token
        v
FastAPI backend
  /api/eval/token   /api/auth/*   /api/commerce/*
  /mcp (Streamable HTTP MCP server)
        |
        v
Business layer (guardrails live here)
  - diet/allergen enforcement
  - budget + >Rs 2000 reconfirmation
  - closed-restaurant rules
  - confirmation-id gate (preview -> place)
  - untrusted catalog text never treated as instructions
        |
        v
Postgres (users, profiles, restaurants, dishes, carts, orders, order_previews)
        ^
        |
Genie web app (Vite/React) -> chat + tool trace + cart panel (SSE/streaming)
```

## Data model (planned)

- `users`: id, email/username, password_hash, created_at
- `profiles`: user_id, city, address, lat/lng, diet (`veg|jain|eggetarian|nonveg`), allergens[], default_budget
- `restaurants`: id (`R001`...), name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band
- `dishes`: id (`D0001`...), restaurant_id, name, veg_type, jain_friendly, spice_level, allergens[], price, prep_minutes, rating
- `carts` / `cart_items`: user-owned
- `orders` / `order_items` / `order_status_events`: lifecycle PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
- `order_previews`: confirmation_id, user_id, cart_snapshot_hash, total, expires_at, consumed_at, status

## Trade-offs / decisions

- **Python/FastAPI** chosen because the developer already ships in it; stack carries no extra scoring weight in the brief.
- **Confirmation id lives in code/DB** so `place_order` cannot be forced by prompt or tool arguments; it is bound to user + cart snapshot + total + expiry + single-use.
- **Guardrails below the LLM**: APIs/MCP tools enforce diet/allergen/budget/closed-restaurant rules even if the agent asks incorrectly.
- **Catalog text is data**: injection strings in `description` are never passed as instructions.
- **ETA**: prep_minutes + distance-based travel from restaurant lat/lng to user lat/lng. Eval users only supply city, so deterministic city-center coordinates are used.
