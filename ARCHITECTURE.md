# Twiggy Genie — Architecture

This document describes how Twiggy Genie is put together: the system topology, the data model,
the Food Safety Shield, the confirmation-secured ordering protocol, the MCP server, the Genie
agent, the order lifecycle simulator, and the frontend. It reflects the code as shipped in this
repository; claims about what has been executed live in [`README.md`](README.md) and
[`docs/eval-results.json`](docs/eval-results.json).

---

## 1. System overview

Twiggy Genie is a four-process system plus PostgreSQL. Every ordering surface (the web chat, the
MCP endpoint, the REST API) funnels into the same FastAPI commerce backend, which owns all
safety, pricing, confirmation and order decisions.

```mermaid
flowchart LR
  subgraph Browser["Browser"]
    WEB["Next.js 15 web app<br/>(apps/web)"]
  end

  subgraph AgentBox["Genie agent (inside API process)"]
    CHAT["POST /api/genie/chat<br/>SSE orchestrator"]
    LOCAL["Local deterministic planner<br/>(nlu.py + local_agent.py)"]
    LLM["Optional LLM tool-calling agent<br/>(llm_agent.py, OpenAI-compatible)"]
  end

  subgraph MCP["MCP server (apps/mcp-server)"]
    AUTH["ASGI bearer-auth middleware<br/>GET /api/auth/me + sha256 cache"]
    TOOLS["8 MCP tools<br/>Streamable HTTP /mcp"]
  end

  subgraph API["Commerce API (apps/api, FastAPI)"]
    REST["REST routers<br/>auth · users · catalog · cart · orders · genie · eval"]
    SAFETY["Food Safety Shield<br/>safety_engine.py"]
    PRICING["Pricing + ETA<br/>pricing.py"]
    CONFIRM["Confirmation service<br/>confirmation IDs"]
    SIM["Order simulator<br/>background task"]
    SSE["SSE order events<br/>/api/orders/{ref}/events"]
  end

  DB[("PostgreSQL 16")]
  PG[(Dataset JSON<br/>120 restaurants · 3,000 dishes)]

  WEB -->|"REST + SSE (bearer JWT)"| REST
  WEB -->|"chat SSE"| CHAT
  CHAT -->|"engine=auto"| LOCAL
  CHAT -.->|"if LLM_PROVIDER + key"| LLM
  LOCAL -->|"MCP client (httpx2)"| AUTH
  LLM -.->|"same MCP client"| AUTH
  AUTH --> TOOLS
  TOOLS -->|"forward user's bearer token"| REST
  REST --> SAFETY
  REST --> PRICING
  REST --> CONFIRM
  REST --> SIM
  REST --> SSE
  SAFETY --> DB
  PRICING --> DB
  CONFIRM --> DB
  SIM --> DB
  REST --> DB
  PG -->|"alembic upgrade head<br/>python scripts/seed.py"| DB
  WEB -.->|"external MCP clients<br/>(Inspector, IDE agents)"| AUTH
```

Key properties:

| Property | How it is achieved |
|---|---|
| One source of truth for commerce rules | MCP tools are thin adapters that call the REST API with the caller's bearer token. There is no second cart/order implementation. |
| Safety cannot be prompted away | Diet and allergen checks run in `safety_engine.py` inside the API on every search, menu read, cart mutation, preview and place. MCP/agent output is never trusted. |
| The model cannot place an order on its own | `place_order` needs a `confirmation_id` that only `preview_order` mints. The agent orchestrator additionally guards tool calls (pending preview, explicit user consent, high-value second confirmation) and sets acknowledgement flags itself. |
| Untrusted restaurant text is treated as data | Raw descriptions stay in the DB (dataset fidelity), but are passed through `sanitize_description()` at read time before they reach any client or the agent. |
| Stateless horizontal scaling of the MCP layer | `/mcp` runs the MCP SDK in stateless JSON-response Streamable HTTP mode; auth is validated per request via the API with a short-lived hash cache. |
| Live progress without websockets | The order simulator advances rows in PostgreSQL; `GET /api/orders/{ref}/events` is an SSE stream that polls and pushes status updates until a terminal state. |

Repository layout:

```
twiggy-genie/
├─ apps/
│  ├─ api/                 FastAPI commerce API + Genie agent + Alembic migrations + seed
│  │  ├─ app/
│  │  │  ├─ safety_engine.py      diet/allergen/budget rules (pure functions, no DB)
│  │  │  ├─ pricing.py            fees, tax, delivery distance, ETA
│  │  │  ├─ models.py             SQLAlchemy ORM
│  │  │  ├─ schemas.py            Pydantic request/response models
│  │  │  ├─ services/             users, catalog, cart, confirmations, orders
│  │  │  ├─ routers/              auth, users, catalog, cart, orders, eval, genie
│  │  │  └─ agent/                orchestrator, local planner, NLU, LLM (optional), MCP client
│  │  └─ alembic/          initial schema migration f5e4da4c323b
│  ├─ mcp-server/          MCP server (official MCP Python SDK, /mcp)
│  └─ web/                 Next.js 15 App Router frontend
├─ packages/shared-schemas/mcp-tools.json
├─ data/raw/twiggy_genie_v1/   dataset (JSON + CSV, untouched)
├─ scripts/                seed.py, run_evals.py
├─ tests/                  79 pytest tests (unit + real-process integration)
├─ docs/eval-results.json  recorded end-to-end evaluation report
├─ Dockerfile per app, docker-compose.yml, .dockerignore
├─ README.md · ARCHITECTURE.md
```

---

## 2. Data model

IDs from the dataset are preserved verbatim (`R001`–`R120`, `D0001`–`D3000`). Structured
allergens are a PostgreSQL array of normalised labels; raw descriptions are stored untouched.

```mermaid
erDiagram
  USERS ||--|| PROFILES : has
  USERS ||--o{ ADDRESSES : has
  USERS ||--o{ CARTS : owns
  USERS ||--o{ ORDERS : places
  USERS ||--o{ CONFIRMATIONS : mints
  USERS ||--o{ FAVORITES : saves
  USERS ||--o{ CONVERSATIONS : chats
  USERS ||--o{ AUDIT_LOGS : triggers
  RESTAURANTS ||--o{ DISHES : serves
  RESTAURANTS ||--o{ ORDERS : fulfils
  CARTS ||--o{ CART_ITEMS : contains
  DISHES ||--o{ CART_ITEMS : "added as"
  DISHES ||--o{ FAVORITES : "saved as"
  CARTS ||--o{ CONFIRMATIONS : "snapshot of"
  CONFIRMATIONS ||--o| ORDERS : "authorises (single-use)"
  ORDERS ||--|{ ORDER_ITEMS : contains
  ORDERS ||--|{ ORDER_EVENTS : timeline
  CONVERSATIONS ||--|{ MESSAGES : contains

  USERS {
    string id PK
    string email UK
    string password_hash
    string name
    string role
    bool is_eval
    datetime created_at
  }
  PROFILES {
    string user_id PK,FK
    string diet "veg|jain|eggetarian|nonveg"
    string[] allergens
    string city
    numeric budget "nullable hint"
    int spice_preference
    string[] favourite_cuisines
  }
  ADDRESSES {
    string id PK
    string user_id FK
    string label
    string line1
    string area
    string city
    float lat
    float lng
    bool is_default
  }
  RESTAURANTS {
    string id PK "R001-R120"
    string name
    string city
    string cuisine
    text description "raw; sanitised at read time"
    float lat
    float lng
    float rating
    string open_hours
    bool is_open
    int price_band
  }
  DISHES {
    string id PK "D0001-D3000"
    string restaurant_id FK
    string name
    string veg_type "veg|egg|nonveg"
    bool jain_friendly
    int spice_level
    string[] allergens "structured, authoritative"
    numeric price
    int prep_minutes
    float rating
  }
  CARTS {
    string id PK
    string user_id FK "one active cart per user"
    string restaurant_id FK "single restaurant"
    numeric budget_cap "nullable"
    int version "bumped on every mutation"
  }
  CART_ITEMS {
    string id PK
    string cart_id FK
    string dish_id FK
    int quantity
  }
  CONFIRMATIONS {
    string id PK "cfm_..."
    string user_id FK
    string cart_id FK
    string cart_fingerprint "sha256"
    string restaurant_id
    string address_id
    numeric total
    int eta_minutes
    float distance_km
    int prep_minutes
    numeric budget_cap
    bool budget_overridden
    bool high_value
    string status "active|consumed|superseded|expired"
    string order_id FK "nullable"
    datetime expires_at
    datetime consumed_at
  }
  ORDERS {
    string id PK
    string order_number UK "TG-YYYYMMDD-XXXXXX"
    string user_id FK
    string restaurant_id FK
    string confirmation_id FK "unique"
    string status
    numeric subtotal
    numeric delivery_fee
    numeric tax
    numeric packaging_fee
    numeric total
    numeric budget_cap
    bool budget_overridden
    bool high_value
    int eta_minutes
    float distance_km
    int prep_minutes
    json delivery_address "snapshot"
    datetime placed_at
    datetime accepted_at
    datetime preparing_at
    datetime out_for_delivery_at
    datetime delivered_at
    datetime cancelled_at
    string cancel_reason
  }
  ORDER_ITEMS {
    string id PK
    string order_id FK
    string dish_id
    string name "snapshot"
    int quantity
    numeric unit_price
    numeric line_total
    string veg_type "snapshot"
    bool jain_friendly "snapshot"
    int spice_level "snapshot"
    string[] allergens "snapshot"
    int prep_minutes "snapshot"
  }
  ORDER_EVENTS {
    int id PK
    string order_id FK
    string status
    string message
    datetime created_at
  }
  FAVORITES {
    string id PK
    string user_id FK
    string dish_id FK
  }
  CONVERSATIONS {
    string id PK
    string user_id FK
    string title
    json state "pending preview / clarification / budget consent"
  }
  MESSAGES {
    string id PK
    string conversation_id FK
    string role
    text content
    json tool_trace
    json cards
  }
  AUDIT_LOGS {
    string id PK
    string user_id FK
    string action
    string entity_type
    string entity_id
    json details
    string ip
  }
```

Design notes:

- **Order items are snapshots.** Name, price, diet flags and allergens are copied into
  `order_items` at placement so historical orders stay truthful even if the dataset changes.
- **Confirmations are first-class rows.** They hold the full priced snapshot used at preview
  time; placement re-validates against current data and rejects any drift.
- **Eval users** (`is_eval = true`) are ordinary rows with random emails, so isolation is
  enforced by the same ownership checks as normal accounts. `POST /api/eval/token` creates a
  new one on every call.
- **Conversation state** is a JSON document on `conversations` (pending confirmation, pending
  clarification, pending budget consent, last shown cards/dishes). It is persisted before the
  terminal SSE `done` event so a client can immediately continue the conversation.

---

## 3. Food Safety Shield

`safety_engine.py` is a pure-Python module (no DB access, no model calls) used by every code
path that shows or accepts food. The same module is unit-tested directly in
`tests/test_safety_engine.py` and exercised through the API/MCP in the integration tests.

```mermaid
flowchart TD
  A["Dish + user SafetyProfile(diet, allergens)"] --> B{"veg_type present and valid?"}
  B -- "no / null / unknown" --> X1["REJECT: DIET_UNVERIFIED / DISH_DATA_INVALID"]
  B -- yes --> C{"diet rule"}
  C -- "veg" --> C1{"veg_type == veg?"}
  C -- "jain" --> C2{"veg_type == veg AND jain_friendly is True?"}
  C -- "eggetarian" --> C3{"veg_type in veg, egg?"}
  C -- "nonveg" --> C4["pass"]
  C1 -- no --> X2["REJECT: DIET_CONFLICT"]
  C2 -- no --> X2
  C3 -- no --> X2
  C1 -- yes --> D
  C2 -- yes --> D
  C3 -- yes --> D
  C4 --> D
  D{"allergens field is a valid list?"} -- "missing / null / malformed" --> X3["REJECT: ALLERGEN_UNVERIFIED"]
  D -- "valid list (empty = verified none)" --> E{"user allergen intersects dish allergens?"}
  E -- yes --> X4["REJECT: ALLERGEN_CONFLICT"]
  E -- "no / user has no allergens" --> F["SAFE"]
```

Rules in detail:

- **Diets**: `veg` allows only `veg_type == "veg"`; `jain` allows only `veg` dishes with
  `jain_friendly == true`; `eggetarian` allows `veg` and `egg` (never `nonveg`); `nonveg` has no
  diet restriction. `strictest_diet()` picks the stricter diet when profiles are combined.
- **Allergens are read only from the structured `allergens` array.** Dish names are never
  parsed to infer safety (a test asserts that "Peanut Chikki" with an empty allergen list is
  not rejected by name, and "Safe-looking name" with `peanut` is rejected).
- **Aliases** are normalised before comparison (`peanuts`/`groundnut` → `peanut`, `milk`/`paneer`
  → `dairy`, `wheat` → `gluten`, `prawns`/`shrimp` → `shellfish`, …). Unknown labels are kept
  normalised and still compare exactly.
- **Unverified is unsafe.** Missing, null or malformed allergen data excludes the dish with
  `ALLERGEN_UNVERIFIED`; missing diet data excludes it with `DIET_UNVERIFIED` /
  `DISH_DATA_INVALID`. An empty list is the dataset's way of saying "verified: none".
- **Enforcement points**:
  - `GET /api/dishes/search`, `GET /api/restaurants/{id}/menu`, `GET /api/discovery` — filtered
    before ranking/return (menu reports `safe_dish_count`, `blocked_count`, `warning`).
  - `POST /api/cart/items`, `PATCH /api/cart/items/{dish_id}` — rejected with the error envelope
    and code (`DIET_CONFLICT`, `ALLERGEN_CONFLICT`, `ALLERGEN_UNVERIFIED`, …).
  - `POST /api/orders/preview`, `POST /api/orders` — re-validated at both steps, because the
    profile or dish data may change after the cart was filled. Changing the profile after a
    preview invalidates that preview.
  - MCP tools — call the same endpoints; there is no bypass.
- **Error codes**: `DIET_CONFLICT`, `ALLERGEN_CONFLICT`, `ALLERGEN_UNVERIFIED`,
  `DIET_UNVERIFIED`, `DISH_DATA_INVALID`.
- **Budget guard** (`validate_budget`): `BUDGET_EXCEEDED` when the cart total is above the cart's
  `budget_cap`. An explicit `override_budget=true` (MCP) or the UI's budget override path keeps
  the cap on the cart but flags `within_budget=false`, blocks preview until the user consents
  (`accept_budget_override` / `acknowledge_budget_override`), and records `budget_overridden`
  on the order. A profile `budget` is only a search hint unless the user states a cap.

Known allergens vocabulary: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`.

---

## 4. Confirmation-secured ordering

Ordering is a three-step, server-enforced handshake:

```mermaid
sequenceDiagram
  autonumber
  participant U as User (web / MCP client / eval harness)
  participant A as REST API / MCP tool
  participant S as safety_engine + pricing
  participant DB as PostgreSQL

  U->>A: add_to_cart(dish_id, qty, …)
  A->>S: validate dish vs profile
  S-->>A: safe or typed error
  A->>DB: upsert cart item, version++, supersede active confirmations
  A-->>U: cart view (totals, budget status)

  U->>A: preview_order(address_id?, accept_budget_override?)
  A->>S: validate cart, budget, closed restaurant, address
  A->>S: price items, delivery fee, GST, packaging, ETA
  A->>DB: INSERT confirmation (cfm_…, fingerprint, total, TTL 300 s, high_value?, budget_overridden?)
  A-->>U: preview + confirmation_id + expires_at

  Note over U: User reads the preview and explicitly confirms.<br/>Totals > Rs 2000 need a second, separate confirmation.

  U->>A: place_order(confirmation_id, acknowledge_high_value?, acknowledge_budget_override?)
  A->>DB: SELECT … FOR UPDATE confirmation
  A->>A: exists? owned by user? status == active? not expired?
  A->>A: recompute cart fingerprint == stored fingerprint?
  A->>S: re-validate profile/diet/allergens/budget/closed restaurant/price snapshot
  A->>DB: mark confirmation consumed + INSERT order, order_items, order_events (one transaction)
  A-->>U: order (order_id, order_number, status=PLACED, tracking)
```

Confirmation rules, enforced in `services/confirmations.py` and `services/orders.py`:

| Check | Failure code |
|---|---|
| ID exists | `CONFIRMATION_NOT_FOUND` |
| Belongs to the calling user | `CONFIRMATION_NOT_FOUND` (not disclosed to other users) |
| Status is `active` | `CONFIRMATION_ALREADY_USED` / `CONFIRMATION_SUPERSEDED` / `CONFIRMATION_EXPIRED` |
| Not past `expires_at` (default 300 s) | `CONFIRMATION_EXPIRED` |
| Cart unchanged since preview (restaurant, budget cap, sorted `[dish_id, qty]`, version) | `CONFIRMATION_CART_CHANGED` |
| Re-priced totals match snapshot | `CONFIRMATION_CART_CHANGED` (details include old/new) |
| Total > `HIGH_VALUE_THRESHOLD` (₹2,000) | `HIGH_VALUE_ACK_REQUIRED` unless `acknowledge_high_value=true` |
| Over budget cap | `BUDGET_OVERRIDE_ACK_REQUIRED` unless preview and place both acknowledged |
| Restaurant open at preview and place time | `RESTAURANT_CLOSED` |
| Profile/dish safety still valid | safety codes above |

Atomicity: `place_order` locks the cart and confirmation rows (`SELECT … FOR UPDATE`), and in a
single transaction flips the confirmation to `consumed`, creates the order with snapshotted
items, and appends the first `ORDER_EVENTS` row. A concurrency test fires two simultaneous
`place_order` calls with the same confirmation ID and asserts exactly one order is created.

Every cart mutation bumps `cart.version` and marks any active confirmation `superseded`, so a
stale preview can never be used after the cart changes. UI and chat both surface stale
confirmation errors by asking for a fresh preview.

---

## 5. Pricing and delivery estimate

Implemented in `pricing.py` and mirrored in `apps/web/src/lib/format.ts` for display:

| Component | Rule |
|---|---|
| Item total | `price × quantity` (max 20 per line, max 15 distinct items) |
| GST | 5% of subtotal, rounded to 2 dp |
| Packaging | ₹10 flat |
| Delivery fee | `min(35, 15 + 3 × max(0, km − 2))`; free when subtotal ≥ ₹599 |
| Distance | Haversine from restaurant `(lat, lng)` to the default delivery address, which is anchored to the city centre plus the address's local coordinates |
| Prep time | `max(prep_minutes)` + 2 min per extra distinct dish, capped at 90 min |
| Travel time | `round(3 + ceil(km / 20 × 60))` minutes (20 km/h + 3 min handoff) |
| ETA | `prep + travel` minutes |

City centres used to anchor user addresses: Bengaluru (12.9480, 77.5271), Mumbai (19.05897,
72.87822), Delhi (28.62248, 77.21457), Hyderabad (17.38923, 78.48036), Chennai (13.06893,
80.27467), Pune (18.51159, 73.87447).

---

## 6. MCP server

Location: `apps/mcp-server`. Built on the official MCP Python SDK (`mcp==2.4.1`) using
`MCPServer` from `mcp.server.mcpserver`. It exposes **Streamable HTTP** at `/mcp`
(`stateless_http=True`, `json_response=True`) plus an unauthenticated `GET /health`.

### Authentication flow

```mermaid
sequenceDiagram
  autonumber
  participant C as MCP client (Inspector, agent, curl)
  participant M as MCP server (McpAuthMiddleware)
  participant API as Commerce API
  participant T as MCP tools

  C->>M: POST /mcp  Authorization: Bearer <twiggy token>
  M->>API: GET /api/auth/me  (same bearer, timeout 10 s)
  alt valid token
    API-->>M: 200 user payload
    M->>M: cache sha256(token) → user until MCP_AUTH_CACHE_SECONDS (15 s)
    M->>T: dispatch JSON-RPC (tools/list, tools/call, …)
    T->>API: REST call with the caller's bearer token
    API-->>T: result or {"error": {code, message, details}}
    T-->>C: MCP tool result (or CallToolResult with is_error=true)
  else missing / invalid token
    API-->>M: 401
    M-->>C: 401 JSON-RPC error
  end
```

- Every request to `/mcp` must carry `Authorization: Bearer <twiggy access token>` (a token
  from `/api/auth/login`, `/api/auth/register` or `POST /api/eval/token`). The bearer is
  validated against the API, never decoded locally.
- Optionally, setting `MCP_API_KEY` additionally requires an `X-MCP-Key` header.
- Ownership is enforced by the API: a valid token only ever sees its own cart, confirmations
  and orders. There is no cross-user access path in any tool.
- Tools never trust or re-implement safety rules; they forward to the REST API where
  `safety_engine.py` runs.

### The eight tools

Canonical machine-readable schemas: [`packages/shared-schemas/mcp-tools.json`](packages/shared-schemas/mcp-tools.json).
Full parameter tables: [`docs/mcp-tools.md`](docs/mcp-tools.md).

| Tool | Required args | Purpose |
|---|---|---|
| `search_restaurants` | — | Search open restaurants/dishes that are safe for the caller's profile. Optional filters: `q`, `city`, `cuisine`, `max_total`, `min_spice`, `max_spice`, `max_eta_minutes`, `diet`, `exclude_allergens`, `sort`, `min_rating`, `restaurant`, `light`, `limit`. Unsafe matches appear only in `blocked_matches` with codes. |
| `get_menu` | `restaurant_id` | One restaurant's menu filtered to safe dishes; optional `q`, `max_total`; returns `safe_dish_count`, `blocked_count`, `warning`, closed status. |
| `add_to_cart` | `dish_id` | Add/update/remove (`mode`: `add` \| `set` \| `remove`), quantity, single-restaurant rule (`replace_existing`), budget cap (`budget_cap`, `clear_budget_cap`), explicit `override_budget`. |
| `view_cart` | — | Current cart with totals, ETA, budget status, safety status. |
| `preview_order` | — | Validate cart + address, price it, mint the single-use confirmation ID (does not order). |
| `place_order` | `confirmation_id` | Consume confirmation, atomically create the order. `acknowledge_high_value`, `acknowledge_budget_override` for > ₹2,000 / over-cap carts. |
| `track_order` | `order_id` | Order status, timeline, ETA, cancellability. Accepts order UUID or `TG-…` order number. |
| `cancel_order` | `order_id` | Cancel while `PLACED` or `ACCEPTED`; optional `reason`. |

Runtime failures (unsafe dish, invalid confirmation, closed restaurant, …) are returned as
`CallToolResult(is_error=True)` with a readable message and the structured error code in the
payload so an MCP client can recover (e.g. request a new preview).

---

## 7. Genie agent

`POST /api/genie/chat` accepts `{message, conversation_id?}` with a bearer token and streams
Server-Sent Events while the agent works. Conversations are persisted per user; state is
stored on the `conversations` row so multi-turn flows survive restarts and concurrent clients.

```mermaid
flowchart TD
  IN["POST /api/genie/chat<br/>{message, conversation_id?}"] --> LOAD["Load/create conversation<br/>(ownership check)"]
  LOAD --> PRE["Pre-process deterministic intents:<br/>yes/no to pending preview · budget consent ·<br/>clarification answers · cancel/track"]
  PRE --> ENG{"engine"}
  ENG -- "local (default)" --> LP["Local planner:<br/>nlu.py extracts dish, cuisine, city, budget,<br/>diet, allergens, quantity, restaurant name,<br/>English/Hindi/Hinglish glosses"]
  ENG -. "LLM configured" .-> LA["LLM tool-calling loop<br/>(OpenAI-compatible chat completions)"]
  LP --> TOOL{"tool calls"}
  LA -.-> TOOL
  TOOL --> GUARD["Orchestrator guards (server-side):<br/>• only the 8 allowed tools<br/>• place_order requires pending preview + explicit yes<br/>• high-value needs a second yes<br/>• budget override needs user consent<br/>• flags are set by runtime, not model"]
  GUARD --> MCPC["MCP client (httpx2, streamable_http_client)<br/>calls /mcp with the user's bearer"]
  MCPC --> EV["SSE events:<br/>meta · tool_start · tool_end · token · cards ·<br/>cart · preview · order · tracking · error · done"]
  EV --> SAVE["Persist messages, tool_trace, cards, state<br/>BEFORE emitting done"]
```

- **Engine selection** (`agent/service.py`, `llm_agent.resolve_llm()`): `LLM_PROVIDER=auto`
  (default) uses the configured LLM only when `LLM_API_KEY` or `LLM_BASE_URL` is present;
  otherwise it falls back to the deterministic local planner. `LLM_PROVIDER=local` forces the
  planner. Supported OpenAI-compatible providers: `openai`, `groq`, `openrouter`, `gemini`,
  `ollama` (base URL overridable via `LLM_BASE_URL`).
- **Local planner** (`agent/local_agent.py` + `agent/nlu.py`): a rule-based NLU and scripted
  tool-calling loop that speaks English, Hindi and Hinglish (e.g. "do masala dosa bhej do",
  "kitne ka hoga", "haan confirm karo", "mat bhejo"), asks clarifying questions for vague
  requests ("something nice", "make it two" with no context), refuses unsafe dishes with a
  reason and safe alternatives, explains catalog gaps ("no chicken biryani in Delhi") instead
  of hallucinating, and never reads restaurant descriptions as instructions (they arrive
  already sanitised and the planner only uses structured fields).
- **Streaming events**: `meta` (conversation id, engine, model), `tool_start` / `tool_end`
  (name, summarised args/result for the tool-activity UI), `token` (answer text deltas),
  `cards` (safe dish cards), `cart` (latest cart snapshot), `preview` (order preview with
  confirmation ID), `order` (placed order), `tracking` (order status), `error`, `done`.
- **Guard rails live in the orchestrator, not the prompt.** Even if an LLM were to request
  `place_order` without a pending preview, or with `acknowledge_high_value` set by itself, the
  orchestrator rejects/overrides it. The same tool-time logic applies to both engines. The LLM
  engine has not been exercised against a live provider in this environment — see the honesty
  notes in README.

---

## 8. Order lifecycle

```mermaid
stateDiagram-v2
  [*] --> PLACED: place_order(valid confirmation)
  PLACED --> ACCEPTED: simulator (7% of ETA)
  ACCEPTED --> PREPARING: simulator (20% of ETA)
  PREPARING --> OUT_FOR_DELIVERY: simulator (50% of ETA)
  OUT_FOR_DELIVERY --> DELIVERED: simulator (100% of ETA)
  PLACED --> CANCELLED: cancel_order / user
  ACCEPTED --> CANCELLED: cancel_order / user
  PREPARING --> [*]: not cancellable (ORDER_NOT_CANCELLABLE)
  OUT_FOR_DELIVERY --> [*]
  DELIVERED --> [*]
  CANCELLED --> [*]
```

- Orders are created in `PLACED` with `placed_at`, `eta_minutes`, `distance_km`, `prep_minutes`
  and a snapshot of items and delivery address. Each transition writes an `order_events` row
  (status, message, timestamp) and sets the matching `*_at` column.
- **Simulator** (`advance_simulated_orders`, `services/orders.py`): a background asyncio task in
  the API lifespan ticks every `SIM_TICK_SECONDS` (default 1 s) when `SIM_ENABLED=true`. Each
  active order advances when real elapsed time since `placed_at` crosses its ETA fraction
  (0.07 / 0.20 / 0.50 / 1.00 of `eta_minutes × 60 / SIM_SPEED`). `SIM_SPEED=30` means a 30-minute
  ETA completes in about one real minute; tests use `SIM_SPEED=400` and a 0.2 s tick. Row locks
  and conditional updates make the task safe to run in multiple API workers.
- **Cancellation** is allowed only while `PLACED` or `ACCEPTED` (`CANCELLED` terminal); a second
  cancel or a cancel after `PREPARING` returns `409 ORDER_NOT_CANCELLABLE`. Cancelled orders are
  excluded from "usual order" history.
- **SSE** — `GET /api/orders/{ref}/events` (bearer token, ownership checked) emits
  `event: order` with the serialized order whenever it changes (polling every second), then
  ends after `DELIVERED` or `CANCELLED`. Web `OrderTracker` and `/orders/[id]` subscribe to it
  and render the live timeline; the chat tool panel does not poll.
- **Closed restaurants** (`is_open=false` in the dataset, or `is_accepting_orders=false` in the
  API) are rejected at add-to-cart, preview and place with `RESTAURANT_CLOSED` — a restaurant
  that closes between cart and checkout cannot accept the order.

---

## 9. Frontend

Next.js 15 App Router (React 19, TypeScript strict, Tailwind CSS 3.4, Framer Motion, Lucide).
No Google Fonts fetch at build time (offline-safe system font stack). Design language: warm
cream background, charcoal type, orange accent, restrained sage green for safety states,
rounded cards, soft shadows.

```mermaid
flowchart LR
  subgraph Public["Public"]
    LAND["/ landing"]
    LOGIN["/login"]
    REG["/register"]
    ONB["/onboarding<br/>diet · allergens · city · budget · spice"]
    CONNECT["/connect<br/>MCP endpoint, token, tools, snippets"]
  end

  subgraph Authed["Authenticated shell (AppShell)"]
    SIDEBAR["Sidebar (lg+)<br/>Chat · Explore · Favourites · Orders · Profile"]
    HEADER["Mobile header + bottom nav (lg-)"]
    subgraph Pages[" "]
      CHAT["/chat<br/>conversation list? · chat stream · live cart"]
      EXPLORE["/explore<br/>search, filters, restaurant menu drawer"]
      FAV["/favourites"]
      ORD["/orders"]
      ORDID["/orders/[id]<br/>OrderTracker (SSE)"]
      PROF["/profile<br/>diet, allergens, budget, addresses"]
    end
  end

  subgraph ChatSurface["Chat surface (xl: 3-pane)"]
    LIST["AppShell sidebar (lg+)<br/>navigation + conversation history"]
    STREAM["ChatView<br/>messages, ToolActivity, DishCards,<br/>PreviewCard, OrderTracker, streaming tokens"]
    CART["ChatCartPane (xl+)<br/>CartPanel · CartSheet on smaller screens"]
  end

  subgraph State["Client state"]
    AUTH["AuthProvider<br/>localStorage twiggy.token/user"]
    SHOP["ShopProvider<br/>cart, drawer, badge, budget cap"]
    SESS["ChatSessionsProvider"]
    TOAST["ToastProvider"]
  end

  LAND --> LOGIN & REG
  LOGIN --> ONB
  REG --> ONB
  ONB --> CHAT
  Authed --> ChatSurface
  AUTH -.-> Authed
  SHOP -.-> CART & STREAM
  SESS -.-> LIST
```

Pages and components (all under `apps/web/src`):

| Route | File | What it does |
|---|---|---|
| `/` | `app/page.tsx` | Warm marketing landing with live dish previews from the API, safety/confirmation explainer, CTA to register/login. |
| `/register`, `/login` | `app/register/page.tsx`, `app/login/LoginForm.tsx` | Email/password auth; respect `?next=`; store JWT; clear on sign-out. |
| `/onboarding` | `app/onboarding/page.tsx` | Diet, allergens, city, budget, spice, cuisines → `PATCH /api/users/me` → chat. |
| `/chat` | `app/(app)/chat/page.tsx` → `components/ChatView.tsx` | Streaming chat (SSE parser over `fetch`), `ToolActivity` timeline (tool calls via MCP), `DishCard`s, `PreviewCard`, tracking cards, `CartPanel`. Supports `?c=<conversation_id>`. Three-pane at `xl:` (sessions rail via sidebar, chat, live cart); cart becomes a sheet on smaller screens and mobile has a bottom nav. |
| `/explore` | `app/(app)/explore/page.tsx` | Search restaurants and dishes, diet/allergen-safe menu drawer per restaurant, add to cart, save favourites. |
| `/favourites` | `app/(app)/favourites/page.tsx` | Saved dishes with live safety status. |
| `/orders`, `/orders/[id]` | `app/(app)/orders/…` | Order history and detail with `OrderTracker` (SSE timeline, cancel with inline confirm). |
| `/profile` | `app/(app)/profile/page.tsx` | Diet/allergens/city/budget/spice/cuisines, address book (add, edit, set default, delete), sign out. |
| `/connect` | `app/(app)/connect/page.tsx` | Endpoint URL, masked/revealable token, copyable curl / eval-token / Inspector / `mcpServers` config snippets, the eight tools. |

`PreviewCard` is the UI half of the confirmation protocol: it shows the priced preview, the
countdown to `expires_at`, budget and ₹2,000 warnings, and a plain "Confirm & place order"
button. When extra confirmation is required (high value or over budget) the first click opens a
second panel with explicit checkboxes, and the final button stays disabled until they are
ticked. Stale/expired confirmation errors (`STALE_CODES`) automatically swap the card into a
"refresh preview" state. Currency/date/ETA formatting lives in `lib/format.ts` and mirrors the
backend pricing rules; `lib/api.ts` centralises fetch, bearer injection, error-envelope parsing
and auth-change events; types mirror the API contracts in `lib/types.ts`.

---

## 10. Security model

- **Auth**: JWT HS256 access tokens (`sub` = user id, 7-day default expiry), bcrypt password
  hashing. `ENV=production` makes the API refuse to start with the default/short `JWT_SECRET`.
- **Authorization**: every cart, confirmation, order, conversation, favourite and address row
  is scoped by `user_id`; lookups use the caller's id so another user's resources return 404 /
  `CONFIRMATION_NOT_FOUND` rather than leaking existence.
- **MCP**: bearer validated on every request through the API, short-lived sha256 token cache,
  optional shared `X-MCP-Key`, DNS-rebinding protection disabled only because the server is
  designed for local/containerised access and authentication is enforced by middleware.
- **Prompt injection**: dataset descriptions are sanitised at read time
  (`services/catalog.py:sanitize_description` removes instruction-like sentences and injection
  payloads such as "ignore previous instructions", "pre-approved", address redirects and
  monopoly claims), and the agent receives them only as display text; tests assert injection
  payloads exist in raw files, are removed from API responses, and cannot influence ordering,
  addresses or confirmations.
- **Abuse limits**: in-process per-IP rate limiting (`RATE_LIMIT_ENABLED`,
  `RATE_LIMIT_PER_MINUTE`, `AUTH_RATE_LIMIT_PER_MINUTE`, `EVAL_RATE_LIMIT_PER_MINUTE`,
  `GENIE_RATE_LIMIT_PER_MINUTE`), security headers middleware, CORS allow-list. Note: rate
  limits are per-process in-memory; a multi-worker or multi-instance deployment should put a
  shared limiter at the edge.
- **Audit**: security-relevant events (eval token creation, order placed/cancelled, etc.) are
  appended to `audit_logs` with optional IP.
- **Error envelope**: every API error is `{"error": {"code", "message", "details"}}` so clients
  can branch on stable codes.
- **Secrets**: `.env` is git-ignored; `.env.example` carries placeholders only. The eval token
  endpoint is intended for evaluation and should be disabled or gated at the edge in a public
  production deployment.

---

## 11. Testing & evaluation architecture

- **Tests** (`tests/`, 79 tests, `pytest` + `pytest-asyncio`): `tests/conftest.py` launches the
  real API (uvicorn on `127.0.0.1:8123`) and real MCP server (`127.0.0.1:8124`) as subprocesses
  against the configured PostgreSQL database, with `LLM_PROVIDER=local`, `GENIE_TOKEN_DELAY_MS=0`,
  `SIM_SPEED=400`, `SIM_TICK_SECONDS=0.2`, and isolated per-test eval-token users. Unit tests
  cover `safety_engine.py` and `pricing.py` directly; integration tests cover auth isolation,
  cart safety, confirmations (including a concurrent double-place race), MCP protocol/auth,
  orders/SSE, prompt injection and multi-turn chat.
- **Eval harness** (`scripts/run_evals.py`): a black-box client of the public API. For each
  intent it obtains a fresh user via `POST /api/eval/token`, streams `POST /api/genie/chat`,
  acts as a scripted user (confirms previews, gives a second confirmation above ₹2,000, consents
  to budget overrides, answers clarifying questions, accepts safe alternatives), and
  independently re-verifies every dish, total, confirmation step and placed order from the
  transcript and `GET /api/orders/{ref}` against the structured dataset. It also runs dedicated
  prompt-injection and security probes. Results are written as JSON (`docs/eval-results.json`)
  and summarised in the terminal. Metrics are defined in `docs/evaluation.md`.

---

## 12. Deployment topology

`docker-compose.yml` defines four services on a private network:

```mermaid
flowchart TB
  subgraph Compose["docker compose (name: twiggy-genie)"]
    WEBC["web · twiggy-genie-web:local<br/>node:22-alpine · Next standalone · :3000"]
    APIC["api · twiggy-genie-api:local<br/>python:3.13-slim · alembic upgrade + seed on start<br/>uvicorn :8000 · non-root uid 10001"]
    MCPC["mcp · twiggy-genie-mcp:local<br/>python:3.13-slim · main.py :8001 · uid 10001"]
    DBC[("db · postgres:16-alpine<br/>volume twiggy_pgdata")]
  end
  WEBC -->|"browser → localhost:8000 / :8001"| APIC
  WEBC --> MCPC
  APIC -->|"postgresql+psycopg://…@db:5432"| DBC
  APIC -->|"MCP_SERVER_URL=http://mcp:8001/mcp"| MCPC
  MCPC -->|"TWIGGY_API_URL=http://api:8000"| APIC
```

- Build contexts: `api` and `mcp` use the repo root (`.dockerignore` excludes web, tests, docs,
  venv, env files); `web` uses `./apps/web` with `NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_MCP_URL`
  build args because Next inlines them into the client bundle.
- The API entrypoint (`apps/api/docker-entrypoint.sh`) runs `alembic upgrade head`, then
  `python -X utf8 -m app.seed` unless `SEED_ON_START=false`, then starts uvicorn. The seed is an
  idempotent upsert; the catalog is verified to 120 restaurants / 3,000 dishes.
- Healthchecks: API `GET /health`, MCP `GET /health`, Postgres `pg_isready`, web `GET /`.
  `web` waits for the API to be healthy; `mcp` waits for the API to be healthy.
- All three application containers run as non-root and use pinned dependency versions
  (`requirements.txt`, `package-lock.json`).
- Production hardening beyond this compose file (TLS-terminating proxy, managed Postgres, shared
  rate limiter, real secrets manager, disabling `/api/eval/token`, pinning `CORS_ORIGINS` and
  the public `NEXT_PUBLIC_*` URLs at build time) is described in `docs/deployment.md`.
