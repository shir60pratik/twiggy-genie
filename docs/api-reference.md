# REST API reference

Base URL: `http://localhost:8000` (local / Compose). OpenAPI is served at `/docs` and
`/openapi.json`; this page is a curated guide, not a replacement for the generated schema.

- **Auth header:** `Authorization: Bearer <jwt>` on everything except `GET /`, `GET /health`,
  `GET /api/health`, `POST /api/auth/register`, `POST /api/auth/login` and
  `POST /api/eval/token`.
- **Content type:** `application/json` for requests and responses, except SSE endpoints
  (`text/event-stream`).
- **Error envelope** (every non-2xx response):

```json
{ "error": { "code": "ALLERGEN_CONFLICT", "message": "This dish contains peanut, which is on your allergen profile.", "details": { "dish_id": "D0010", "allergens": ["peanut"] } } }
```

Common codes: `VALIDATION_ERROR` (422/400), `UNAUTHORIZED` (401), `FORBIDDEN` (403),
`NOT_FOUND` (404), `RATE_LIMITED` (429), `CONFLICT` (409), `INTERNAL_ERROR` (500); feature codes
are listed in [security-and-safety.md](security-and-safety.md).

---

## Health & meta

| Method | Path | Notes |
|---|---|---|
| GET | `/` | Service banner: name, version, docs path, MCP URL, tool names |
| GET | `/health` | `{"status":"ok","service":"twiggy-genie-api","version":"1.0.0"}`; also reports DB status (`database: "up"`) on `/api/health` |
| GET | `/api/health` | Same plus `database`, `llm_engine` (resolved engine/model), simulator info |

## Auth — `/api/auth`

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/api/auth/register` | `{name, email, password (≥8), city?, diet?, allergens?, budget?}` | `{token, token_type:"bearer", user}` — creates a default address for the city and logs in |
| POST | `/api/auth/login` | `{email, password}` | `{token, token_type, user}` |
| GET | `/api/auth/me` | — | `{id, name, email, role, is_eval, created_at, profile:{diet, allergens, city, budget, spice_preference, favourite_cuisines}, addresses:[…]}` |

Unknown email and wrong password return the same `401 INVALID_CREDENTIALS` message; registering
an existing email returns `409 EMAIL_TAKEN`.

## Users & profile — `/api/users`

`user` shape as returned by `/api/auth/me`: `{id, name, email, role, is_eval, created_at, profile, addresses}` where
`profile = {diet, allergens, city, budget, spice_preference, favourite_cuisines}` and
`address = {id, label, line1, area, city, lat, lng, is_default, created_at}`.

| Method | Path | Body | Notes |
|---|---|---|---|
| GET | `/api/users/me` | — | Current user |
| PATCH | `/api/users/me` | any of `name`, `diet`, `allergens`, `city`, `budget`, `clear_budget:true`, `spice_preference` (0–5), `favourite_cuisines` | Returns updated user. Changing diet/allergens also revalidates/invalidates outstanding previews (`CONFIRMATION_CART_CHANGED` on place if the cart is no longer safe). `budget:null`/`clear_budget` clears the hint. |
| GET | `/api/users/me/favorites` | — | Saved dishes with live safety status (`safe_for_you`, reasons if now unsafe) |
| POST | `/api/users/me/favorites` | `{dish_id}` | Idempotent save |
| DELETE | `/api/users/me/favorites/{dish_id}` | — | Remove |
| GET | `/api/users/me/usual` | — | Usual order derived from non-cancelled order history |
| POST | `/api/users/me/addresses` | `{label?, line1, area?, city, lat?, lng?, is_default?}` | First address becomes default; `is_default:true` moves the default |
| PATCH | `/api/users/me/addresses/{id}` | any of the above | Ownership-checked; `ADDRESS_NOT_FOUND` if missing or foreign |
| DELETE | `/api/users/me/addresses/{id}` | — | If the default is removed, another address is promoted; the last remaining address returns `LAST_ADDRESS` |

The profile `budget` is a **search hint** (used by the agent when the user states no budget); a
hard cap is set per cart (`budget_cap`).

## Catalog

All catalog reads are filtered by the caller's Food Safety Shield. Public (no auth) access is
not offered: a user profile is always required to know which dishes are safe.

| Method | Path | Query | Response |
|---|---|---|---|
| GET | `/api/restaurants` | `city`, `cuisine`, `q`, `veg_only`, `min_rating`, `open_now`, `max_eta_minutes`, `max_price`, `limit` | Restaurants with safe-dish counts and `is_accepting_orders` |
| GET | `/api/restaurants/{restaurant_id}` | — | Restaurant detail (description sanitised at read time) |
| GET | `/api/restaurants/{restaurant_id}/menu` | `eligible_only` (default true), `q`, `max_total` | `restaurant` (with `is_accepting_orders`, sanitised description), `dishes` (safe only), `safe_dish_count`, `blocked_count`, `warning` (closed / hidden items) |
| GET | `/api/dishes/search` | `q`, `city`, `cuisine`, `max_total`, `min_spice`, `max_spice`, `max_eta_minutes`, `diet`, `exclude_allergens` (repeatable), `sort=relevance\|rating\|eta\|price`, `min_rating`, `restaurant`, `light`, `limit` | Same shape as MCP `search_restaurants`: `results`, `restaurants`, `total_eligible`, `blocked_matches`, `near_misses`, `excluded_counts`, `applied_filters`, `safety` |
| GET | `/api/dishes/{dish_id}` | — | Dish detail with `safety` verdict for the caller (unsafe dishes return the verdict and reasons rather than pretending to be available) |
| GET | `/api/discovery` | — | Home sections: `trending`, `spicy`, `quick`, `best_veg`, `budget`, `usual`, `favourites` (all safe-filtered) |

Dish card fields include `dish_id`, `name`, `restaurant_id`, `restaurant_name`, `city`,
`cuisine`, `price`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `prep_minutes`,
`rating`, `eta_minutes`, `total_for_one`, `match_reasons`. Unsafe matches returned in
`blocked_matches` carry `dish_id`, `name`, `restaurant_id` and a `reasons` array of codes
(`ALLERGEN_CONFLICT`, `DIET_CONFLICT`, `ALLERGEN_UNVERIFIED`, …).

## Cart — `/api/cart`

One active cart per user, single restaurant per cart. Every mutation bumps `version` and
supersedes active confirmations for that cart.

| Method | Path | Body | Notes |
|---|---|---|---|
| GET | `/api/cart` | — | Full cart view (see below) |
| POST | `/api/cart/items` | `{dish_id, quantity? (default 1), mode?: "add"\|"set"\|"remove" (default add), budget_cap?, clear_budget_cap?, replace_existing?, override_budget?}` | Re-validated against safety every time. `quantity` ≤ 20 per line (`MAX_ITEM_QUANTITY`), ≤ 15 distinct items. |
| PATCH | `/api/cart/items/{dish_id}` | `{quantity}` | `quantity > 0` upserts absolute quantity; `quantity: 0` removes the line |
| DELETE | `/api/cart/items/{dish_id}` | — | Remove the line |
| DELETE | `/api/cart` | — | Clear the cart |
| POST | `/api/cart/replace` | `{from_dish_id, to_dish_id, quantity?}` | Atomically replace one dish with another from the same restaurant |

Cart view shape:

```jsonc
{
  "items": [{ "dish_id": "D0001", "name": "Mysore Masala Dosa", "quantity": 1, "unit_price": 343.0, "line_total": 343.0, "veg_type": "veg", "jain_friendly": true, "allergens": [...], "safety_note": "…" }],
  "restaurant": { "id": "R001", "name": "…", "city": "Bengaluru", "is_accepting_orders": true, "distance_km": 2.7 },
  "restaurant_open": true,
  "totals": { "subtotal": 343.0, "delivery_fee": 17.0, "tax": 17.15, "packaging_fee": 10.0, "free_delivery": false, "distance_km": 2.7, "total": 387.15 },
  "eta_minutes": 21,
  "budget": { "cap": 500.0, "within_budget": true, "over_by": 0.0, "remaining": 112.85 },
  "within_budget": true,
  "can_preview": true,
  "safety": { "ok": true, "profile": { "diet": "veg", "allergens": ["peanut"] } },
  "version": 3
}
```

Budget behaviour: if `budget_cap` is set and the change pushes the total over it, the request is
rejected with `400/409 BUDGET_EXCEEDED` unless `override_budget:true` (explicit consent). With
an override the line is kept, `within_budget:false`, `over_by > 0`, `can_preview:false` until
the preview is called with `accept_budget_override:true`.

Cart errors: `DIET_CONFLICT`, `ALLERGEN_CONFLICT`, `ALLERGEN_UNVERIFIED`, `DIET_UNVERIFIED`,
`DISH_DATA_INVALID`, `RESTAURANT_CLOSED`, `CART_RESTAURANT_MISMATCH` (retry with
`replace_existing:true` after the user agrees), `BUDGET_EXCEEDED`, `QUANTITY_LIMIT` (max 20 per
line), `CART_LIMIT` (max 15 distinct items), `INVALID_QUANTITY`, `INVALID_MODE`,
`INVALID_BUDGET`, `DISH_NOT_FOUND`, `CART_ITEM_NOT_FOUND`.

## Orders — `/api/orders`

### `POST /api/orders/preview`

Body (all optional): `{address_id?, delivery_instructions? (≤300 chars), accept_budget_override?}`.

- Validates cart non-empty, restaurant open, every item safe for the current profile, address.
- Prices with the current pricing rules and mints a confirmation.
- Response: `{confirmation_id, expires_in_seconds, expires_at, items, totals:{subtotal,
  delivery_fee, tax, tax_rate, packaging_fee, free_delivery, distance_km, total}, eta_minutes,
  delivery_estimate, restaurant, address, budget:{cap, over_budget, over_by, overridden?},
  high_value, requires_high_value_confirmation, high_value_threshold, next_step}`.
- Errors: `EMPTY_CART`, `RESTAURANT_CLOSED`, `ADDRESS_NOT_FOUND` / `ADDRESS_REQUIRED` (no
  delivery address), safety codes, `BUDGET_EXCEEDED` / `BUDGET_OVERRIDE_ACK_REQUIRED` (over cap
  without `accept_budget_override:true`).
- Calling preview again for the same cart supersedes the previous active confirmation.

### `POST /api/orders`

Body: `{confirmation_id, acknowledge_high_value?: false, acknowledge_budget_override?: false}`.

- Verifies confirmation ownership, status `active`, not expired, cart fingerprint and re-priced
  totals unchanged, restaurant open, profile/dish safety, budget and high-value acknowledgements.
- Atomically marks the confirmation `consumed`, creates the order (+ snapshotted items + first
  timeline event), clears the cart.
- Response: order object (below) with `status: "PLACED"`.
- Errors: `CONFIRMATION_NOT_FOUND` (unknown or another user's), `CONFIRMATION_EXPIRED`,
  `CONFIRMATION_ALREADY_USED`, `CONFIRMATION_SUPERSEDED`, `CONFIRMATION_CART_CHANGED`,
  `HIGH_VALUE_ACK_REQUIRED`, `BUDGET_OVERRIDE_ACK_REQUIRED`, `RESTAURANT_CLOSED`, safety codes.

### Order object

```jsonc
{
  "order_id": "d91c5185-…",
  "order_number": "TG-20261224-0EC29E",
  "status": "PLACED",                  // PLACED | ACCEPTED | PREPARING | OUT_FOR_DELIVERY | DELIVERED | CANCELLED
  "status_label": "Order placed",
  "can_cancel": true,
  "restaurant": { "id": "R001", "name": "…", "city": "…", "cuisine": "…" },
  "items": [{ "dish_id": "D0001", "name": "…", "quantity": 1, "unit_price": 343.0, "line_total": 343.0, "veg_type": "veg", "jain_friendly": true, "spice_level": 2, "allergens": [...] }],
  "totals": { "subtotal": 343.0, "delivery_fee": 17.0, "tax": 17.15, "packaging_fee": 10.0, "total": 387.15 },
  "budget_cap": null, "budget_overridden": false, "high_value": false,
  "eta_minutes": 21, "distance_km": 2.7, "prep_minutes": 16,
  "delivery_address": { "label": "Home", "line1": "…", "area": "…", "city": "…" },
  "delivery_instructions": null,
  "placed_at": "…", "accepted_at": null, "preparing_at": null, "out_for_delivery_at": null,
  "delivered_at": null, "cancelled_at": null, "cancel_reason": null,
  "estimated_delivery_at": "…",
  "tracking": { "is_terminal": false, "can_cancel": true, "progress_percent": 0, "current_step": "PLACED", "steps": [...] },
  "timeline": [{ "status": "PLACED", "label": "Order placed", "at": "…", "done": true, "current": true }],
  "events": [{ "status": "PLACED", "message": "Order placed. Waiting for the restaurant to accept.", "created_at": "…" }]
}
```

### Other order endpoints

| Method | Path | Notes |
|---|---|---|
| GET | `/api/orders` | `?limit=` (default 30), newest first, caller's orders only |
| GET | `/api/orders/{order_ref}` | `order_ref` is the order UUID **or** the `TG-…` order number; foreign/unknown → `404 NOT_FOUND` |
| GET | `/api/orders/{order_ref}/events` | **SSE** (`text/event-stream`). Emits `event: order` with the full order object immediately and on every change (1 s poll), heartbeat comments in between; stream ends after `DELIVERED` or `CANCELLED`. |
| POST | `/api/orders/{order_ref}/cancel` | Body optional `{reason?}`. Allowed only in `PLACED` or `ACCEPTED`; otherwise `409 ORDER_NOT_CANCELLABLE` (details include the current status and a hint). Returns the updated order with `status: "CANCELLED"`. |

The order lifecycle is advanced by the background simulator (`SIM_ENABLED`, `SIM_SPEED`,
`SIM_TICK_SECONDS`); accepted orders progress through `ACCEPTED → PREPARING →
OUT_FOR_DELIVERY → DELIVERED` and cannot be cancelled once `PREPARING`.

## Genie agent — `/api/genie`

| Method | Path | Notes |
|---|---|---|
| POST | `/api/genie/chat` | Body `{message (1–2000 chars), conversation_id?}`. Returns SSE. Events: `meta`, `token`, `tool_start`, `tool_end`, `cards`, `cart`, `preview`, `order`, `tracking`, `error`, `done`. Unknown `conversation_id` → `404 CONVERSATION_NOT_FOUND` (also enforced as JSON before streaming). |
| GET | `/api/genie/conversations` | Caller's conversations (id, title, updated_at, preview) |
| POST | `/api/genie/conversations` | `{title?}` — create an empty conversation |
| GET | `/api/genie/conversations/{id}` | Conversation with messages, `tool_trace`, `cards` |
| PATCH | `/api/genie/conversations/{id}` | `{title}` rename |
| DELETE | `/api/genie/conversations/{id}` | Delete |
| GET | `/api/genie/suggestions` | Starter prompt chips for the chat empty state |
| GET | `/api/genie/status` | Engine info, MCP URL, readiness |
| GET | `/api/genie/engine` | Resolved engine/provider/model and available engines |

SSE frame format:

```
event: token
data: {"text":"Here are "}

```

Tool calls made by the agent go to the MCP server with the same bearer token. The
conversation state (pending preview, pending clarification, budget consent) is persisted on the
conversation row before `done` is sent.

## Evaluation — `/api/eval`

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/api/eval/token` | `{diet, allergens: [], city, budget?}` | `{"token": "<jwt>"}` — a fresh isolated user (`is_eval=true`, unique email `eval+…@eval.twiggy.local`) with an address in the given city. No other fields are returned. |

Validation: `diet` must be one of `veg`, `jain`, `eggetarian`, `nonveg`; `city` 2–60 chars
(must be a known city for address anchoring); `allergens` up to 30 labels; `budget` optional,
`0 < budget ≤ 100000`. Errors use the standard envelope (`VALIDATION_ERROR`). Rate-limited by
`EVAL_RATE_LIMIT_PER_MINUTE`.
