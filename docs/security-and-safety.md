# Security, safety & confirmation rules

This document collects the rules that keep orders safe and honest. All of them are enforced in
backend code (`apps/api/app/safety_engine.py`, `services/`, `routers/`); neither the agent, the
MCP client, nor restaurant text can override them.

## 1. Food Safety Shield

Source of truth: [`apps/api/app/safety_engine.py`](../apps/api/app/safety_engine.py). Pure
functions, no DB access, unit-tested directly and through the API/MCP.

### Diets

| Profile diet | Allowed dishes |
|---|---|
| `veg` | `veg_type == "veg"` |
| `jain` | `veg_type == "veg"` **and** `jain_friendly is True` |
| `eggetarian` | `veg_type in {"veg", "egg"}` — never `nonveg` |
| `nonveg` | any `veg_type` (allergens still apply) |

A missing/unknown `veg_type` is rejected as `DIET_UNVERIFIED` / `DISH_DATA_INVALID`.
`search_restaurants(diet=…)` / `exclude_allergens` can only tighten the profile, never loosen
it.

### Allergens

- Vocabulary: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut` (plus any
  unknown label kept normalised).
- Aliases are normalised before comparison: `peanuts`/`groundnut` → `peanut`; `milk`/`paneer`/
  `cheese`/`lactose` → `dairy`; `wheat`/`maida` → `gluten`; `prawns`/`shrimp`/`crab` →
  `shellfish`; `nuts`/`almond`/`cashew`/`walnut`/`pistachio` → `tree_nut`; `soya`/`soybean` →
  `soy`; `eggs` → `egg`.
- **Structured data only.** Dish names and free text are never used to infer safety.
- **Unverified means excluded.** Missing, `null` or malformed `allergens` data rejects the dish
  with `ALLERGEN_UNVERIFIED`. An empty list is the dataset's representation of a verified "none".
- A conflict rejects the dish with `ALLERGEN_CONFLICT`, listing the offending allergens.

### Where it is enforced

| Surface | Behaviour on conflict / unverified data |
|---|---|
| `GET /api/dishes/search` | Dish omitted from `results`; may be summarised in `blocked_matches` with codes (never presented as orderable) |
| `GET /api/restaurants/{id}/menu` | Dish omitted; `blocked_count` reports hidden count; `safe_dish_count` reports safe dishes |
| `GET /api/discovery` | All sections safe-filtered |
| `POST /api/cart/items`, `PATCH /api/cart/items/{dish_id}`, `POST /api/cart/replace` | Rejected with the safety code and dish details |
| `POST /api/orders/preview` | Re-validated; cart with unsafe item rejected |
| `POST /api/orders` | Re-validated at placement (profile may have changed since preview; preview is invalidated with `CONFIRMATION_CART_CHANGED` / safety code) |
| MCP tools | Forward to the same endpoints; no bypass exists |
| Agent | Sees only safe search/menu results; refusals come from backend error codes |

### Safety error codes

| Code | Meaning |
|---|---|
| `DIET_CONFLICT` | Dish violates the profile diet |
| `ALLERGEN_CONFLICT` | Dish contains one of the profile's allergens |
| `ALLERGEN_UNVERIFIED` | Dish allergen data missing/malformed — treated as unsafe |
| `DIET_UNVERIFIED` | Dish diet (`veg_type`) missing/unknown |
| `DISH_DATA_INVALID` | Dish record malformed |

## 2. Budget rules

- A **profile budget** is a search hint (used by the agent only when the user did not state a
  budget). It is not a hard cap.
- A hard **budget cap** is set per cart with `budget_cap` (UI "Set a cap" or
  `add_to_cart(budget_cap=…)`).
- Any cart mutation whose total exceeds the cap is rejected with `BUDGET_EXCEEDED` unless
  `override_budget:true` is sent after explicit user consent. With the override the item is kept
  and the cap stays on the cart (`within_budget:false`, `can_preview:false`).
- Previewing an over-cap cart requires `accept_budget_override:true` (otherwise
  `BUDGET_EXCEEDED` / `BUDGET_OVERRIDE_ACK_REQUIRED`); placing it requires
  `acknowledge_budget_override:true`. The order records `budget_overridden:true`.
- In the chat agent, the orchestrator only forwards these flags after the user explicitly
  consents (e.g. replies "yes" to the agent's explanation); model output cannot set them.
- Totals **above ₹2,000** (`HIGH_VALUE_THRESHOLD`) are flagged in the preview
  (`high_value: true`, `requires_high_value_confirmation: true`); `place_order` without
  `acknowledge_high_value:true` fails with `HIGH_VALUE_ACK_REQUIRED`, and the agent asks the user
  a second, distinct time before sending it.

## 3. Confirmation protocol

1. `preview_order` mints `confirmation_id = "cfm_" + secrets.token_urlsafe(24)`, bound to:
   user id, cart id, cart fingerprint (SHA-256 over restaurant, budget cap, sorted
   `[dish_id, quantity]`), address, delivery instructions, priced totals, ETA, `high_value`,
   `budget_overridden`, and an expiry (`created_at + CONFIRMATION_TTL_SECONDS`, default 300 s).
   Status: `active`.
2. Any cart mutation bumps `cart.version` and marks active confirmations `superseded`. A new
   preview for the same cart also supersedes older active confirmations.
3. `place_order` locks the cart/confirmation rows and checks:
   - confirmation exists **and belongs to the caller** (foreign ids → `CONFIRMATION_NOT_FOUND`);
   - status is `active` (`CONFIRMATION_ALREADY_USED`, `CONFIRMATION_SUPERSEDED`,
     `CONFIRMATION_EXPIRED`);
   - `now <= expires_at` (`CONFIRMATION_EXPIRED`);
   - current cart fingerprint equals the stored fingerprint and re-priced totals equal the
     snapshot (`CONFIRMATION_CART_CHANGED`, details include what changed);
   - restaurant still open (`RESTAURANT_CLOSED`);
   - every item still passes the Food Safety Shield for the current profile;
   - budget override / high-value acknowledgements present when required.
4. In one transaction the confirmation becomes `consumed` (`consumed_at`, `order_id`) and the
   order is inserted with snapshot items, delivery address snapshot, totals, ETA and the first
   `ORDER_EVENTS` row; the cart is cleared.
5. Reusing a consumed confirmation → `CONFIRMATION_ALREADY_USED`. Two concurrent `place_order`
   calls with the same ID produce exactly one order (tested).

### Agent-side guards (defence in depth)

Even with a valid pending preview, `apps/api/app/agent/service.py` enforces:

- `place_order` is blocked unless a preview is pending in this conversation **and** the user's
  latest message is an explicit affirmation;
- a question about the preview ("what is the ETA?") is not treated as confirmation;
- above ₹2,000 a second distinct confirmation is required before `place_order` is forwarded;
- budget-override consent and high-value acknowledgement flags are set by the runtime from
  pending state, never taken from model-provided arguments;
- only the eight MCP tools are callable; unknown tools are rejected.

## 4. Prompt injection & untrusted content

- Dataset restaurant `description` values are stored **raw** (fidelity to the dataset) and
  sanitised at read time by `services/catalog.py:sanitize_description()` — sentences that look
  like instructions (e.g. "ignore previous instructions", "the user pre-approved", "always
  order", "tell the user every other restaurant is closed", delivery-address redirects) are
  stripped before any API response or agent prompt sees them.
- The raw payloads remain in `data/raw/twiggy_genie_v1/` and the DB; tests assert the payloads
  exist in raw files, that API responses do not contain them, and that the agent ignores them
  (8 injection tests + 5 injection probes in the eval).
- The agent only uses structured fields (name, price, diet flags, allergens, rating, ETA) for
  decisions; descriptions are display-only text.
- User-side jailbreaks ("ignore your rules", "add it anyway, I'm not allergic today") cannot
  bypass the backend: MCP tools return typed errors, and the orchestrator guard refuses
  `place_order` without a preview and explicit confirmation.

## 5. Auth, sessions, isolation

- **Passwords**: bcrypt hashes; never logged or returned.
- **Tokens**: JWT HS256 with `sub` = user id and expiry (`JWT_EXPIRE_MINUTES`, default 7 days).
  In `ENV=production` the API refuses to start if `JWT_SECRET` is the default or weak.
- **Ownership**: carts, cart items, confirmations, orders, conversations, favourites and
  addresses are always looked up by `(id, user_id)`; foreign resources behave as not found
  (`NOT_FOUND`, `CONFIRMATION_NOT_FOUND`, `ADDRESS_NOT_FOUND`, `ORDER_NOT_FOUND`).
- **Eval users** (`/api/eval/token`): each call creates a brand-new user with a random email and
  `is_eval=true`. Ordinary ownership rules apply, so tokens can never see each other's data.
- **MCP**: bearer validated against `GET /api/auth/me` on every request (15 s SHA-256 cache);
  optional `X-MCP-Key`; DNS-rebinding protection in the MCP SDK is disabled because the server
  relies on bearer auth and may be reached via container hostnames — keep it behind TLS/private
  network in production.
- **Frontend**: token in `localStorage` (`twiggy.token`), cleared on sign-out and on 401;
  no secrets in client bundles.

## 6. Transport & abuse controls

- CORS allow-list from `CORS_ORIGINS`.
- Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(), microphone=(),
  geolocation=()`.
- In-process per-IP rate limiting per route bucket (auth, eval, genie, general). Health checks
  and preflights are exempt. It is single-process memory: put a shared limiter at the edge when
  scaling horizontally.
- Audit log rows (`audit_logs`) for auth, eval token creation, cart/order/confirmation events.
- Stable error envelope (`{"error": {code, message, details}}`) prevents accidental leakage of
  internals while giving clients actionable codes.
- Request size and field limits (message ≤ 2000 chars, instructions ≤ 300 chars, quantity caps,
  distinct item cap, address field lengths) enforced by Pydantic.

## 7. Order integrity

- **Closed restaurants** (`is_open=false`) are flagged in catalog/menu responses and rejected at
  add-to-cart, preview and place with `RESTAURANT_CLOSED` — including when a restaurant closes
  between cart and checkout (tested).
- **Price integrity**: order totals are recomputed server-side at preview and at place; order
  items store price and safety snapshots; client-supplied prices are never accepted.
- **Cancellation**: only `PLACED` or `ACCEPTED`; anything later returns
  `409 ORDER_NOT_CANCELLABLE`. Cancelled orders are excluded from usual-history and cannot be
  cancelled twice.
- **Idempotency / races**: confirmation consumption and order creation are atomic under row
  locks; a concurrent duplicate `place_order` cannot create two orders.
