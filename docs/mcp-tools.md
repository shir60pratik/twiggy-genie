# MCP server & tools reference

The Twiggy Genie MCP server lives in `apps/mcp-server` and is built on the official MCP Python
SDK (`mcp==2.4.1`, `mcp.server.mcpserver.MCPServer`). It exposes **Streamable HTTP** at `/mcp`
with stateless JSON responses (`stateless_http=True`, `json_response=True`) and a small
unauthenticated health endpoint.

| Item | Value |
|---|---|
| Transport | Streamable HTTP (JSON-RPC 2.0 over POST, `Accept: application/json, text/event-stream`) |
| Endpoint | `http://localhost:8001/mcp` (local & Docker Compose host port; container port `8001`) |
| Auth | `Authorization: Bearer <twiggy access token>` on **every** request to `/mcp` |
| Optional second factor | `X-MCP-Key: <MCP_API_KEY>` when `MCP_API_KEY` is set (empty = disabled) |
| Health | `GET /health` → `{"status":"ok","service":"twiggy-genie-mcp",…}` (no auth) |
| Upstream | `TWIGGY_API_URL` (alias `API_URL`), default `http://localhost:8000`; Compose sets `http://api:8000` |
| Auth cache | SHA-256(token) → user, TTL `MCP_AUTH_CACHE_SECONDS` (default 15) |
| Canonical schemas | `packages/shared-schemas/mcp-tools.json` |

## Authentication and request flow

1. Client sends `POST /mcp` with `Authorization: Bearer <token>`.
2. `McpAuthMiddleware` (a pure-ASGI wrapper around the MCP Streamable HTTP app) extracts the
   bearer. Missing/blank → `401 UNAUTHORIZED` with a `WWW-Authenticate: Bearer` header and a
   JSON error body before any MCP processing. If `MCP_API_KEY` is configured, a missing or
   wrong `X-MCP-Key` → `403 FORBIDDEN`.
3. On a cache miss, the middleware calls `GET {TWIGGY_API_URL}/api/auth/me` with the same
   bearer. Non-200 → `401 UNAUTHORIZED` (`invalid_token`); if the API itself is unreachable →
   `503` (not cached). A valid token is cached by SHA-256 hash until the TTL expires.
4. The MCP SDK dispatches `initialize`, `tools/list`, `tools/call`, … to the eight tools.
5. Each tool forwards the caller's bearer to the commerce REST API. The API re-validates the
   token, resolves the user, and applies ownership, Food Safety Shield, pricing, budget and
   confirmation rules. Tool results are the API's JSON payloads; API errors become
   `CallToolResult(is_error=True)` whose text is `"{CODE}: {message}"` so clients can branch on
   the code.

There is no user identifier parameter in any tool: identity comes only from the bearer token, so
one user can never read or mutate another user's cart, confirmation or order.

Tokens come from `POST /api/auth/register`, `POST /api/auth/login`, or `POST /api/eval/token`
(see the README). A token returned by `/api/eval/token` is a normal token for a freshly created
user.

## Tools (exactly eight)

### `search_restaurants`

Search **open** restaurants and dishes that are safe for the caller's profile. Safety filtering
happens before ranking and uses structured data only. Unsafe dishes are never returned in
`results`; they may appear in `blocked_matches` with reason codes so the agent can explain why a
craving cannot be fulfilled. Dishes with unverified allergen data are excluded.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `q` | string \| null | `null` | Dish or keyword, e.g. `"biryani"`, `"dosa"`, `"paneer"`, `"dessert"`. Omit for general recommendations. |
| `city` | string \| null | profile city | One of `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`. |
| `cuisine` | string \| null | `null` | `South Indian`, `Chinese`, `Street Food`, `Healthy`, `North Indian`, `Seafood`, `Biryani`, `Desserts`. |
| `max_total` | number \| null | `null` | Max all-in price (₹) for one dish: dish + 5% GST + packaging + estimated delivery. |
| `min_spice` | int \| null | `null` | Minimum spice level 0–5 (3+ for "spicy"). |
| `max_spice` | int \| null | `null` | Maximum spice level 0–5 (1–2 for "mild"). |
| `max_eta_minutes` | int \| null | `null` | Maximum ETA (prep + travel). |
| `diet` | `veg`\|`jain`\|`eggetarian`\|`nonveg` \| null | `null` | Extra restriction for this search; can only tighten the profile diet, never loosen it. |
| `exclude_allergens` | string[] \| null | `null` | Extra allergens to exclude (added to profile allergens). |
| `sort` | `relevance`\|`rating`\|`eta`\|`price` \| null | `null` | Sort order (default relevance). |
| `min_rating` | number \| null | `null` | Minimum restaurant rating 0–5. |
| `restaurant` | string \| null | `null` | Restaurant-name filter (case-insensitive; all words must appear). |
| `light` | bool | `false` | True when the user asks for something light. |
| `limit` | int | `6` | Max dish results (1–12). |

Returns: `results` (ranked dish cards with restaurant, price, `eta_minutes`, `total_for_one`,
`match_reasons`), `restaurants` (grouped with `matching_dishes`), `total_eligible`,
`blocked_matches`, `near_misses`, `excluded_counts`, `applied_filters`, `safety`.

### `get_menu`

Safe menu for one restaurant. Only dishes that pass the Food Safety Shield appear in `dishes`;
`blocked_count` reports hidden items. Closed restaurants carry `restaurant.is_accepting_orders =
false` and a `warning`; they cannot accept orders.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `restaurant_id` | string | yes | Restaurant ID such as `R001`. |
| `q` | string \| null | no | Keyword filter inside the menu. |
| `max_total` | number \| null | no | Max all-in price for one dish. |

### `add_to_cart`

Add, update, set or remove a dish. One restaurant per cart. Backend re-validates diet and
allergens and enforces the budget cap on every change. Any mutation bumps the cart version and
supersedes outstanding previews.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `dish_id` | string | required | Dish ID such as `D0001`. |
| `quantity` | int | `1` | 1–20. Ignored for `mode="remove"`. |
| `mode` | `add`\|`set`\|`remove` | `add` | `add` increments, `set` replaces with absolute quantity, `remove` deletes the dish. |
| `budget_cap` | number \| null | `null` | All-in budget cap (₹) for the whole cart. Totals above it are rejected with `BUDGET_EXCEEDED` until explicit override. |
| `clear_budget_cap` | bool | `false` | Remove an existing budget cap. |
| `replace_existing` | bool | `false` | Replace the whole cart with this dish (single-restaurant rule). Use only after the user agrees. |
| `override_budget` | bool | `false` | Only after the user explicitly agrees to exceed their cap: allows this change over the cap while keeping the cap. Preview then needs `accept_budget_override=true` and place needs `acknowledge_budget_override=true`. |

Returns the full updated cart view: `items`, `totals`, `eta_minutes`, `budget`, `restaurant`,
`restaurant_open`, `can_preview`, `safety`, `version`. Common errors: `ALLERGEN_CONFLICT`,
`ALLERGEN_UNVERIFIED`, `DIET_CONFLICT`, `RESTAURANT_CLOSED`, `CART_RESTAURANT_MISMATCH`,
`BUDGET_EXCEEDED`, `QUANTITY_LIMIT`, `CART_LIMIT`, `INVALID_QUANTITY`, `DISH_NOT_FOUND`.

### `view_cart`

No parameters. Returns the current cart with items, live totals, ETA, budget status
(`within_budget`, `over_by`, cap, `can_preview`) and safety status.

### `preview_order`

Validates the cart and creates an order preview with a **single-use confirmation ID**. Does not
place an order.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `address_id` | string \| null | default address | Optional saved address. |
| `delivery_instructions` | string \| null | `null` | Optional instructions (max 300 chars). |
| `accept_budget_override` | bool | `false` | Only after the user explicitly agrees to exceed their cap. |

Returns `confirmation_id` (bound to the user, exact cart, address and total; expires in
`expires_in_seconds`), `expires_at`, `items`, `totals` (`subtotal`, `delivery_fee`, `tax`,
`tax_rate`, `packaging_fee`, `free_delivery`, `distance_km`), `eta_minutes`,
`delivery_estimate`, `restaurant`, `address`, `budget`, `high_value`,
`requires_high_value_confirmation` (true when total > ₹2,000), `next_step`.
Calling `preview_order` again supersedes older confirmation IDs for the same cart.

### `place_order`

Places the order using a `confirmation_id` from the latest `preview_order`. Call only after
explicit user confirmation (and a second explicit confirmation above ₹2,000).

| Parameter | Type | Default | Description |
|---|---|---|---|
| `confirmation_id` | string | required | The `confirmation_id` from the latest preview for this exact cart. |
| `acknowledge_high_value` | bool | `false` | Must be `true` for totals > ₹2,000 after a second explicit confirmation. |
| `acknowledge_budget_override` | bool | `false` | Must be `true` when the preview was over the budget cap and the user agreed to exceed it. |

Backend verifies: confirmation exists and belongs to the caller, is active and unexpired,
cart fingerprint and re-priced totals are unchanged, restaurant is open, every item is still
safe, and profile changes since preview are re-validated. Confirmation is consumed and the
order created atomically. Returns the order (`order_id`, `order_number`, `status`, `items`,
`totals`, `eta_minutes`, `tracking`, `timeline`, …) and clears the cart.

Errors: `CONFIRMATION_NOT_FOUND`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_ALREADY_USED`,
`CONFIRMATION_SUPERSEDED`, `CONFIRMATION_CART_CHANGED`, `HIGH_VALUE_ACK_REQUIRED`,
`BUDGET_OVERRIDE_ACK_REQUIRED`, `RESTAURANT_CLOSED`, and safety codes.

### `track_order`

| Parameter | Type | Required | Description |
|---|---|---|---|
| `order_id` | string | yes | Order UUID or order number such as `TG-20261224-AB12CD`. |

Returns the owner's order with `status`, `status_label`, `timeline`, `items`, `totals`,
`eta_minutes`, `tracking` (`is_terminal`, `can_cancel`, `progress_percent`, …). Unknown or
foreign orders → `NOT_FOUND`.

### `cancel_order`

| Parameter | Type | Required | Description |
|---|---|---|---|
| `order_id` | string | yes | Order UUID or order number. |
| `reason` | string \| null | no | Optional cancellation reason. |

Allowed only while the order is `PLACED` or `ACCEPTED`; otherwise `ORDER_NOT_CANCELLABLE`
(HTTP 409 upstream). Returns the updated order with `status: "CANCELLED"` and its timeline.

## Connection examples

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

- Transport: **Streamable HTTP**
- URL: `http://localhost:8001/mcp`
- Header: `Authorization: Bearer <token>`

Then **Tools → List Tools** (eight tools) and run e.g. `view_cart` or
`search_restaurants {"q":"dosa"}` (only safe dishes are returned; unsafe matches appear in
`blocked_matches`).

### `mcpServers` JSON (IDE / desktop clients that support Streamable HTTP)

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "type": "http",
      "url": "http://localhost:8001/mcp",
      "headers": { "Authorization": "Bearer <token>" }
    }
  }
}
```

### Raw `tools/list` and `tools/call`

```bash
curl -s http://localhost:8001/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'

curl -s http://localhost:8001/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_restaurants","arguments":{"q":"dosa","max_total":400}}}'
```

## Error model

| Layer | Shape |
|---|---|
| Transport/auth failure | HTTP `401` (or `403` for a missing/wrong `X-MCP-Key`) with JSON `error` body before MCP dispatch |
| Tool runtime failure | Normal MCP `tools/call` response with `result.isError = true`; text content is `"<CODE>: <human message>"`, structured content carries the API error when available |
| Unknown tool | Standard JSON-RPC invalid-params / MCP SDK error |

Codes are the same ones the REST API uses (see the README error list and
`docs/security-and-safety.md`).
