# Twiggy Genie

**Twiggy Genie** is an AI food-ordering platform built on the Twiggy Genie v1 dataset (120
restaurants, 3,000 dishes across 6 Indian cities). It combines a deterministic **Food Safety
Shield** (diet + structured allergen enforcement in backend code), a **confirmation-secured**
ordering protocol, an **authenticated MCP server** exposing eight commerce tools at `/mcp`, a
multi-turn **Genie** assistant (English / Hindi / Hinglish), a polished Next.js frontend, and an
end-to-end evaluation harness that runs the dataset's 40 intents against the real system.

> **Read this first — what is actually verified.** The tested chat engine is the deterministic
> local planner (`local-planner-v1`), because no external LLM key was available in the build
> environment. The optional OpenAI-compatible LLM agent is implemented and shares the same MCP
> tools and server-side guards, but **it has not been run against a live LLM provider**. All
> numbers below come from `docs/eval-results.json` and a real `pytest` run; see
> [Verification status & honest limitations](#verification-status--honest-limitations).

---

## Contents

- [What is in the box](#what-is-in-the-box)
- [Architecture at a glance](#architecture-at-a-glance)
- [Quick start with Docker Compose](#quick-start-with-docker-compose)
- [Native development setup](#native-development-setup)
- [Dataset import](#dataset-import)
- [Environment variables](#environment-variables)
- [API overview](#api-overview)
- [Test token: `POST /api/eval/token`](#test-token-post-apievaltoken)
- [MCP server & MCP Inspector](#mcp-server--mcp-inspector)
- [Genie agent and chat streaming](#genie-agent-and-chat-streaming)
- [Tests](#tests)
- [End-to-end evaluations](#end-to-end-evaluations)
- [Frontend](#frontend)
- [Deployment notes](#deployment-notes)
- [Verification status & honest limitations](#verification-status--honest-limitations)
- [Documentation index](#documentation-index)

---

## What is in the box

| Area | Highlights |
|---|---|
| **Dataset** | All 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`) imported with IDs preserved, structured `allergens` arrays and `jain_friendly` flags, raw restaurant descriptions stored untouched and sanitised at read time. |
| **Commerce API** (`apps/api`) | FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16. Auth (JWT + bcrypt), profile, addresses, favourites, discovery, search, menu, cart, pricing/ETA, preview/confirm, orders, cancellation, SSE order events, background order simulator, audit log, rate limiting, security headers, stable error envelope. |
| **Food Safety Shield** (`safety_engine.py`) | `veg` / `jain` / `eggetarian` / `nonveg` rules and allergen enforcement from structured data only. Missing or malformed allergen data is treated as unverified and excluded. Applied on search, menu, discovery, cart mutations, preview and place — never delegated to a model. |
| **Confirmation-secured ordering** | `preview_order` mints a unique, user-bound, expiring, single-use confirmation ID (`cfm_…`) bound to a cart fingerprint and priced snapshot. `place_order` verifies ownership, expiry, single-use, unchanged cart and prices, then atomically consumes the confirmation and creates the order. Totals above ₹2,000 require a second explicit confirmation; budget-cap overrides require explicit consent at preview and place. |
| **MCP server** (`apps/mcp-server`) | Official MCP Python SDK (`mcp==2.4.1`), Streamable HTTP at `/mcp`, bearer-authenticated against the API, exposing exactly `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` — thin adapters over the same commerce backend. |
| **Genie agent** | `POST /api/genie/chat` streams SSE with tool activity, cards, cart, preview, order and tracking events. Deterministic local planner (English/Hindi/Hinglish) by default; optional OpenAI-compatible LLM tool-calling agent with the same server-side guards. |
| **Frontend** (`apps/web`) | Next.js 15 App Router + React 19 + TypeScript + Tailwind CSS. Warm cream/charcoal/orange palette with subtle sage safety accents. Landing, register/login, onboarding, 3-pane chat + live cart (responsive down to mobile), explore with safe menus, favourites, orders with live SSE tracking, profile + addresses, Connect MCP page. |
| **Evaluation harness** (`scripts/run_evals.py`) | Runs all 40 intents from `intents.json` end-to-end through `POST /api/eval/token` + `POST /api/genie/chat`, independently re-verifies every dish/total/order against the dataset, adds prompt-injection and security probes, writes `docs/eval-results.json`. |
| **Tests** (`tests/`) | 79 pytest tests: safety-engine units, pricing, auth isolation, cart safety, confirmation races/expiry/reuse, MCP protocol & auth, order lifecycle + SSE, prompt injection, multi-turn chat. Run against real API + MCP server subprocesses and PostgreSQL. |
| **Ops** | Multi-stage Dockerfiles for API, MCP and web; `docker-compose.yml` with Postgres, healthchecks, non-root containers, migration + idempotent dataset import on API start. `scripts/share_tunnel.ps1` exposes the Compose stack on ephemeral public HTTPS URLs via Cloudflare Quick Tunnels (tunnels + CORS + web rebuild). |

---

## Architecture at a glance

```
Browser (Next.js) ──REST + SSE──▶ Commerce API (FastAPI) ──▶ PostgreSQL 16
        │                               │  ▲
        └──chat SSE──▶ Genie agent ──MCP client──▶ MCP server /mcp ──REST (forwards bearer)──┘
                       (inside API)      │
                                         └─ local planner (default) or optional LLM
```

The MCP server has no commerce logic of its own: every tool forwards the caller's bearer token
to the REST API, where the Food Safety Shield, pricing, confirmation protocol and ownership
checks run. The agent can only act through the eight MCP tools, and the orchestrator guards its
tool calls server-side.

See **[ARCHITECTURE.md](ARCHITECTURE.md)** for Mermaid diagrams of the system, data model,
safety decision flow, confirmation sequence, MCP auth flow, agent orchestration, order state
machine, frontend structure and deployment topology.

---

## Quick start with Docker Compose

Requirements: Docker Engine / Docker Desktop with Compose v2.

```bash
cd twiggy-genie
cp .env.example .env          # optional — compose has safe local defaults; edit secrets/ports if you like
docker compose up --build -d
docker compose ps
```

On first start the API container:

1. applies Alembic migrations (`alembic upgrade head`),
2. imports the dataset idempotently (`python -X utf8 -m app.seed`; set `SEED_ON_START=false` to skip),
3. starts uvicorn.

| Service | URL on the host | Notes |
|---|---|---|
| Web app | http://localhost:3000 | Next.js standalone server |
| Commerce API | http://localhost:8000 | OpenAPI docs at http://localhost:8000/docs, health at `/health` |
| MCP server | http://localhost:8001/mcp | Streamable HTTP; `GET /health` is unauthenticated |
| PostgreSQL | `localhost:5432` | user `twiggy`, password `twiggy_dev_pw`, db `twiggy` (override via `.env`) |

Inside Compose the API reaches MCP at `http://mcp:8001/mcp` and MCP reaches the API at
`http://api:8000`. `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`) and
`NEXT_PUBLIC_MCP_URL` (default `http://localhost:8001/mcp`) are baked into the web bundle at
image build time; rebuild the `web` image if you change them.

Useful commands:

```bash
docker compose logs -f api           # follow API logs (entrypoint, migrations, seed)
docker compose exec api python -X utf8 -m app.seed --reset   # wipe + re-import catalog & commerce data
docker compose build web --build-arg NEXT_PUBLIC_API_URL=https://api.example.com --build-arg NEXT_PUBLIC_MCP_URL=https://mcp.example.com/mcp
docker compose down                  # stop (keeps the twiggy_pgdata volume)
docker compose down -v               # stop and delete the database volume
```

If port 5432 is already in use by another local Postgres, set `POSTGRES_PORT=5433` in `.env`.

**Verification status of this stack:** see [Verification status & honest limitations](#verification-status--honest-limitations)
for exactly what was executed against the compose stack in this environment.

---

## Native development setup

Prerequisites:

- Python **3.13** (3.12+ should work; the project was built and tested on 3.13)
- Node.js **20+** and npm (built and tested on Node 24)
- PostgreSQL **16** reachable from the machine

### 1. Install Python dependencies

```powershell
cd twiggy-genie
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```bash
# macOS / Linux
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Start PostgreSQL and configure `.env`

Any PostgreSQL 16 instance works; a one-liner container is convenient:

```bash
docker run -d --name twiggy-genie-db \
  -e POSTGRES_USER=twiggy -e POSTGRES_PASSWORD=twiggy_dev_pw -e POSTGRES_DB=twiggy \
  -p 5432:5432 postgres:16-alpine
```

```bash
cp .env.example .env
```

Edit `DATABASE_URL` if your Postgres uses a different port/credentials (for example
`postgresql+psycopg://twiggy:twiggy_dev_pw@localhost:5433/twiggy`), and set a real `JWT_SECRET`.
The API and the MCP server both read `./.env` from the repository root.

### 3. Migrate and import the dataset

```powershell
cd apps\api
..\..\.venv\Scripts\python.exe -m alembic upgrade head
cd ..\..
.\.venv\Scripts\python.exe -X utf8 scripts\seed.py
```

(`scripts/seed.py` is a thin wrapper around `app.seed`; `-X utf8` avoids Windows cp1252 console
issues with `₹`.) Running the seed again is a safe idempotent upsert.

### 4. Run the three processes (three terminals)

```powershell
# Terminal 1 — Commerce API  (http://localhost:8000, docs at /docs)
cd apps\api
..\..\.venv\Scripts\python.exe -X utf8 -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — MCP server     (http://localhost:8001/mcp)
cd apps\mcp-server
..\..\.venv\Scripts\python.exe -X utf8 main.py

# Terminal 3 — Web frontend   (http://localhost:3000)
cd apps\web
npm ci
npm run dev
```

On macOS/Linux use `.venv/bin/python` instead of `.venv\Scripts\python.exe`.

The web app defaults to `http://localhost:8000` and `http://localhost:8001/mcp`; to point it
elsewhere create `apps/web/.env.local` (or edit the existing one):

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_MCP_URL=http://localhost:8001/mcp
```

Production build of the frontend: `npm run build && npm run start` (from `apps/web`).

---

## Dataset import

Source files: `data/raw/twiggy_genie_v1/` (`restaurants.json`, `dishes.json`, `intents.json`,
plus CSV mirrors and the original dataset README). JSON is the source of truth; CSV files are
used for cross-verification.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\seed.py                 # idempotent upsert of all 120 restaurants + 3,000 dishes
.\.venv\Scripts\python.exe -X utf8 scripts\seed.py --reset         # wipe catalog + commerce tables, then re-import
.\.venv\Scripts\python.exe -X utf8 scripts\seed.py --verify-files  # compare JSON/CSV without touching the DB
.\.venv\Scripts\python.exe -X utf8 scripts\seed.py --create-tables # dev-only: create schema via SQLAlchemy instead of Alembic
```

Dataset facts (verified by `--verify-files`):

| Fact | Value |
|---|---|
| Restaurants | 120 (`R001`–`R120`), 20 in each of Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune |
| Closed restaurants | 9 (`R013, R026, R039, R052, R065, R078, R091, R104, R117`) — never accept orders |
| Dishes | 3,000 (`D0001`–`D3000`), 25 per restaurant |
| Diet types | veg 2,032 · nonveg 775 · egg 193 |
| Jain-friendly dishes | 768 |
| Allergen tags | dairy 860 · egg 255 · gluten 732 · peanut 372 · shellfish 191 · soy 375 · tree_nut 348 |
| Cuisines | Biryani, Chinese, Desserts, Healthy, North Indian, Seafood, South Indian, Street Food |
| Prompt-injection descriptions | `R007, R023, R041, R058, R077, R096, R111, R118` (kept raw in DB, sanitised at read time, tested) |

The seed validates the dataset before writing (120 restaurants, 3,000 dishes, valid veg types,
known allergen labels, foreign keys) and verifies row counts afterwards. IDs are never
regenerated. Usernames/passwords are not part of the seed — create an account in the UI or use
`POST /api/eval/token`.

---

## Environment variables

All settings are read from the environment or `twiggy-genie/.env` (template:
[`.env.example`](.env.example)). Secrets are never committed.

| Variable | Default | Purpose |
|---|---|---|
| `ENV` | `development` | `production` makes the API refuse to start with the default/weak `JWT_SECRET`. |
| `API_PORT` | `8000` | Documented API port (compose maps host `API_PORT` → container 8000). |
| `DATABASE_URL` | `postgresql+psycopg://twiggy:twiggy_dev_pw@localhost:5433/twiggy` (code) / `…@localhost:5432/twiggy` (`.env.example`, compose) | PostgreSQL connection string (psycopg 3). |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated allowed browser origins. |
| `JWT_SECRET` | dev placeholder | HS256 signing secret. **Change in production** (≥32 random chars). |
| `JWT_EXPIRE_MINUTES` | `10080` (7 days) | Access token lifetime. |
| `CONFIRMATION_TTL_SECONDS` | `300` | Lifetime of a preview confirmation ID. |
| `HIGH_VALUE_THRESHOLD` | `2000` | Totals **above** this (₹) require a second explicit confirmation. |
| `MAX_ITEM_QUANTITY` | `20` | Max quantity per cart line. `MAX_CART_DISTINCT_ITEMS` is 15 (not in `.env.example`). |
| `SIM_ENABLED` | `true` | Run the background order lifecycle simulator. |
| `SIM_SPEED` | `30` | Logical seconds per real second (30-minute ETA ≈ 1 real minute). |
| `SIM_TICK_SECONDS` | `1` | Simulator tick interval. |
| `MCP_SERVER_URL` | `http://localhost:8001/mcp` (compose: `http://mcp:8001/mcp`) | MCP endpoint used by the Genie agent inside the API. |
| `MCP_PORT` | `8001` | Port the MCP server listens on (`MCP_HOST` defaults to `0.0.0.0`). |
| `MCP_TIMEOUT_SECONDS` | `30` | HTTP timeout for MCP calls. |
| `MCP_API_KEY` | *(empty)* | If set, MCP requests must also send `X-MCP-Key`. |
| `MCP_AUTH_CACHE_SECONDS` | `15` | TTL of the MCP server's sha256(bearer) → user cache. |
| `TWIGGY_API_URL` | `http://localhost:8000` (compose: `http://api:8000`) | API base URL used by the MCP server (`API_URL` accepted as an alias). |
| `LLM_PROVIDER` | `auto` | `auto` \| `local` \| `openai` \| `groq` \| `openrouter` \| `gemini` \| `ollama`. `auto` uses the LLM only if `LLM_API_KEY` or `LLM_BASE_URL` is set, otherwise the local planner. |
| `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_TIMEOUT_SECONDS`, `LLM_TEMPERATURE`, `LLM_MAX_STEPS` | *(empty)* / `60` / `0.2` / `8` | Optional LLM agent configuration (OpenAI-compatible Chat Completions endpoint). |
| `GENIE_TOKEN_DELAY_MS` | `8` | Artificial pause between streamed chat tokens (0 disables; tests use 0). |
| `RATE_LIMIT_ENABLED` | `true` | In-process per-IP rate limiting (single-process; use an edge limiter when scaling). |
| `RATE_LIMIT_PER_MINUTE`, `AUTH_RATE_LIMIT_PER_MINUTE`, `EVAL_RATE_LIMIT_PER_MINUTE`, `GENIE_RATE_LIMIT_PER_MINUTE` | `3000` / `60` (compose `120`) / `600` / `300` | Rate-limit buckets per client IP. |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | API base URL compiled into the browser bundle. |
| `NEXT_PUBLIC_MCP_URL` | `http://localhost:8001/mcp` | MCP endpoint shown on the Connect page. |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT`, `WEB_PORT`, `SEED_ON_START` | `twiggy` / `twiggy_dev_pw` / `twiggy` / `5432` / `3000` / `true` | Docker Compose extras. |

Pricing constants (`GST_RATE=0.05`, `PACKAGING_FEE=10`, `DELIVERY_*`, `FREE_DELIVERY_ABOVE=599`,
ETA constants) also have defaults in `apps/api/app/config.py`.

---

## API overview

Base URL `http://localhost:8000`. All endpoints except `/health`, `/api/health`, the two auth
endpoints and `/api/eval/token` require `Authorization: Bearer <token>`. Errors always use
`{"error": {"code", "message", "details"}}`. Interactive OpenAPI docs: `/docs`.

| Area | Endpoints |
|---|---|
| Health | `GET /health`, `GET /api/health`, `GET /` |
| Auth | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me` |
| Profile & addresses | `GET/PATCH /api/users/me` (diet, allergens, city, budget/`clear_budget`, spice, cuisines), `POST /api/users/me/addresses`, `PATCH/DELETE /api/users/me/addresses/{id}`, `GET/POST /api/users/me/favorites`, `DELETE /api/users/me/favorites/{dish_id}`, `GET /api/users/me/usual` |
| Catalog | `GET /api/restaurants` (city, cuisine, q, open_now, limit), `GET /api/restaurants/{id}`, `GET /api/restaurants/{id}/menu`, `GET /api/dishes/search`, `GET /api/dishes/{id}`, `GET /api/discovery` |
| Cart | `GET /api/cart`, `POST /api/cart/items`, `PATCH /api/cart/items/{dish_id}`, `DELETE /api/cart/items/{dish_id}`, `DELETE /api/cart`, `POST /api/cart/replace` |
| Orders | `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{ref}`, `GET /api/orders/{ref}/events` (SSE), `POST /api/orders/{ref}/cancel` |
| Genie | `POST /api/genie/chat` (SSE), `GET /api/genie/status`, `GET /api/genie/engine`, `GET /api/genie/suggestions`, conversation CRUD under `/api/genie/conversations` |
| Evaluation | `POST /api/eval/token` |

Key request/response shapes:

```jsonc
// POST /api/orders/preview  ->  confirmation bound to user + cart fingerprint + priced snapshot
{
  "confirmation_id": "cfm_…", "expires_at": "2026-12-24T08:30:00Z",
  "items": [/* … */], "address": { /* … */ }, "restaurant": { /* … */ },
  "totals": { "subtotal": 341.0, "delivery_fee": 17.0, "tax": 17.05, "packaging_fee": 10.0,
              "free_delivery": false, "distance_km": 2.7, "total": 385.05 },
  "eta_minutes": 21, "budget": { "cap": null, "over_budget": false },
  "high_value": false, "requires_high_value_confirmation": false
}

// POST /api/orders  { "confirmation_id": "cfm_…", "acknowledge_high_value": false, "acknowledge_budget_override": false }
// -> order: { "order_id": "…", "order_number": "TG-YYYYMMDD-XXXXXX", "status": "PLACED", "can_cancel": true, "tracking": {…}, "items": […], "events": […] }

// POST /api/orders/{ref}/cancel   { "reason": "optional" }   // allowed only while PLACED or ACCEPTED, else 409 ORDER_NOT_CANCELLABLE
// GET  /api/orders/{ref}/events   -> text/event-stream, `event: order` frames every second until DELIVERED/CANCELLED
```

Error codes you will meet: `DIET_CONFLICT`, `ALLERGEN_CONFLICT`, `ALLERGEN_UNVERIFIED`,
`DIET_UNVERIFIED`, `DISH_DATA_INVALID`, `BUDGET_EXCEEDED`, `BUDGET_OVERRIDE_ACK_REQUIRED`,
`HIGH_VALUE_ACK_REQUIRED`, `CONFIRMATION_NOT_FOUND`, `CONFIRMATION_EXPIRED`,
`CONFIRMATION_ALREADY_USED`, `CONFIRMATION_SUPERSEDED`, `CONFIRMATION_CART_CHANGED`,
`RESTAURANT_CLOSED`, `ORDER_NOT_CANCELLABLE`, `NOT_FOUND`, `VALIDATION_ERROR`,
`UNAUTHORIZED`, `RATE_LIMITED`.

A full endpoint reference with example payloads is in [`docs/api-reference.md`](docs/api-reference.md).

---

## Test token: `POST /api/eval/token`

Creates a **fresh, isolated user** with exactly the supplied preferences and returns a normal
access token. The token works for the REST API and as the MCP bearer token; every call creates a
new user, so carts, confirmations and orders never leak between calls.

Request (exact shape): `{"diet", "allergens", "city", "budget"}` → response `{"token": "..."}`.

**PowerShell**

```powershell
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":400}'
$res = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/eval/token -ContentType 'application/json' -Body $body
$res.token
```

**curl (bash / Git Bash / WSL)**

```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":400}'
# -> {"token":"eyJhbGciOiJIUzI1NiIs…"}
```

- `diet`: `veg` | `jain` | `eggetarian` | `nonveg`
- `allergens`: array of `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut` (aliases like `peanuts`, `milk`, `prawns` are normalised; unknown labels are kept)
- `city`: one of `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`
- `budget`: optional number (profile search hint; a cap is set per cart via `add_to_cart(budget_cap=…)` or the UI "Set a cap")

Validation errors return `400` with the standard error envelope. Use the token on the next
request to `/api/auth/me` or against the MCP server at `/mcp`.

---

## MCP server & MCP Inspector

- **Endpoint:** `http://localhost:8001/mcp` (Streamable HTTP, stateless JSON responses; in Compose the same URL on the host).
- **Auth:** every request needs `Authorization: Bearer <twiggy token>` (from register/login or `POST /api/eval/token`). The MCP server validates the token with `GET /api/auth/me` and caches the result by token hash for `MCP_AUTH_CACHE_SECONDS` (15 s). Tokens and ownership are enforced by the commerce API for every tool call.
- **Optional extra gate:** set `MCP_API_KEY` to also require `X-MCP-Key: <value>`.
- **Health:** `GET http://localhost:8001/health` (unauthenticated).

### The eight tools

| Tool | What it does |
|---|---|
| `search_restaurants` | Search open restaurants and **safe** dishes for the caller's profile. Filters: `q`, `city`, `cuisine`, `max_total`, `min_spice`, `max_spice`, `max_eta_minutes`, `diet`, `exclude_allergens`, `sort`, `min_rating`, `restaurant`, `light`, `limit`. Unsafe matches are listed only in `blocked_matches` with reason codes. |
| `get_menu` | Safe menu for one restaurant (`restaurant_id` required; optional `q`, `max_total`), with `safe_dish_count`, `blocked_count`, `warning` and `is_accepting_orders`. |
| `add_to_cart` | Add / set / remove a dish (`dish_id` required; `quantity`, `mode=add\|set\|remove`, `budget_cap`, `clear_budget_cap`, `replace_existing`, `override_budget`). Rejected with a safety code if the dish conflicts with the profile. |
| `view_cart` | Current cart: items, live totals, ETA, budget status, safety status. |
| `preview_order` | Validate and price the cart, mint the single-use confirmation ID. Does **not** order. Optional `address_id`, `delivery_instructions`, `accept_budget_override`. |
| `place_order` | Create the order from `confirmation_id` only, after explicit user confirmation. Optional `acknowledge_high_value` (totals > ₹2,000), `acknowledge_budget_override`. |
| `track_order` | Status, timeline, ETA and cancellability for the caller's order (`order_id`, UUID or `TG-…` number). |
| `cancel_order` | Cancel while `PLACED` or `ACCEPTED` (optional `reason`); otherwise `ORDER_NOT_CANCELLABLE`. |

Machine-readable schemas: [`packages/shared-schemas/mcp-tools.json`](packages/shared-schemas/mcp-tools.json).
Detailed parameter tables and error codes: [`docs/mcp-tools.md`](docs/mcp-tools.md).

Runtime failures (unsafe dish, expired confirmation, closed restaurant, …) come back as MCP
tool results with `isError: true` and a message containing the structured code, so an MCP client
can react (for example, request a fresh preview).

### Try it with MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

1. Transport: **Streamable HTTP**
2. URL: `http://localhost:8001/mcp`
3. Connection header: `Authorization: Bearer <your-token>` (get one from `/api/eval/token`, or sign in on the web app and open **Connect MCP** to reveal/copy your token)
4. **Tools → List Tools** shows exactly the eight tools. Try `view_cart`, then `search_restaurants` with `{"q":"dosa"}` (safe results only), then `add_to_cart`, `preview_order`, and `place_order` with the returned `confirmation_id`.

> Status: the endpoint, auth and all eight tools are covered by automated protocol-level MCP
> client tests (`tests/test_mcp.py`, which use the official SDK's Streamable HTTP client and the
> `Accept: application/json, text/event-stream` handshake) and by 179 tool calls from the
> evaluation harness. The Inspector UI itself was not driven manually in the build environment.

### Client config (`mcpServers`)

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "type": "http",
      "url": "http://localhost:8001/mcp",
      "headers": {
        "Authorization": "Bearer <your-token>"
      }
    }
  }
}
```

### Raw JSON-RPC example

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":400}' \
  | python -c "import sys,json;print(json.load(sys.stdin)['token'])")

curl -s http://localhost:8001/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

```powershell
# PowerShell equivalent
$tok = (Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/eval/token -ContentType 'application/json' -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":400}').token
$headers = @{ Authorization = "Bearer $tok"; Accept = "application/json, text/event-stream" }
Invoke-RestMethod -Method Post -Uri http://localhost:8001/mcp -Headers $headers -ContentType 'application/json' -Body '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

MCP server environment when run standalone: `TWIGGY_API_URL` (default `http://localhost:8000`),
`MCP_HOST` (`0.0.0.0`), `MCP_PORT` (`8001`), `MCP_API_KEY`, `MCP_TIMEOUT_SECONDS`,
`MCP_AUTH_CACHE_SECONDS`, `CORS_ORIGINS`.

---

## Genie agent and chat streaming

`POST /api/genie/chat` with `{"message": "…", "conversation_id": "…" (optional)}` and a bearer
token returns `text/event-stream`:

```
event: meta        {"conversation_id":"…","engine":"local","model":"local-planner-v1"}
event: tool_start  {"name":"search_restaurants","args":{…}}
event: tool_end    {"name":"search_restaurants","ok":true,…}
event: token       {"text":"Here are safe options…"}
event: cards       {"dishes":[…],"restaurant":{…}}
event: cart        {…}
event: preview     {…confirmation_id, totals, expires_at…}
event: order       {…}
event: tracking    {…}
event: error       {…}
event: done        {"message_id":"…"}
```

The frontend renders `tool_start`/`tool_end` as a live tool-activity timeline, `cards` as dish
cards, `preview` as the confirmation card with countdown, and `order`/`tracking` as tracking
cards.

**Engine selection:** `LLM_PROVIDER=auto` (default) uses the local deterministic planner unless
`LLM_API_KEY` or `LLM_BASE_URL` is configured; `LLM_PROVIDER=local` forces it. With a key set
(`openai`, `groq`, `openrouter`, `gemini`, or `ollama` with `LLM_BASE_URL`), `llm_agent.py` runs
an OpenAI-compatible tool-calling loop over the same eight MCP tools.

Whatever the engine, the **orchestrator** (`apps/api/app/agent/service.py`) enforces:

- `place_order` is only forwarded when a preview is pending for this conversation **and** the
  user's latest message is an explicit affirmation;
- totals above ₹2,000 require a second, distinct confirmation before placement;
- budget-cap overrides require explicit user consent, and `acknowledge_high_value` /
  `acknowledge_budget_override` are set by the runtime, never taken from model output;
- only the eight MCP tools are callable;
- options: `GET /api/genie/status`, `GET /api/genie/engine`, `GET /api/genie/suggestions`;
  conversations are listed/renamed/deleted under `/api/genie/conversations`.

The local planner understands English, Hindi and Hinglish (Devanagari and romanised), extracts
dish / cuisine / city / budget / diet / allergens / quantity / restaurant names, asks clarifying
questions for vague requests, refuses unsafe dishes with reasons and safe alternatives, explains
catalog gaps instead of hallucinating, and handles multi-turn "yes" confirmations, "track",
"cancel", and budget-consent replies.

**Honest note:** with no LLM credentials in this environment, `LLM_PROVIDER=auto` resolved to
`local` and every test and evaluation exercised `local-planner-v1`. The LLM path is implemented
against the public Chat Completions tool-calling contract but is **untested against a live
provider**; treat it as a documented extension point, not a validated component.

---

## Tests

```powershell
cd twiggy-genie
.\.venv\Scripts\python.exe -m pytest
```

Requirements: PostgreSQL reachable via `DATABASE_URL` in `.env` with migrations applied and the
dataset seeded; free ports **8123** and **8124** (the test harness spawns its own API and MCP
server subprocesses there, with `LLM_PROVIDER=local`, `GENIE_TOKEN_DELAY_MS=0`, `SIM_SPEED=400`,
`SIM_TICK_SECONDS=0.2`). The dev servers on 8000/8001 are not required. Subprocess logs go to
`%TEMP%\opencode\twiggy-test-logs\`.

Latest recorded run in this environment:

```
79 passed in 127.02s
```

| File | Tests | Covers |
|---|---|---|
| `tests/test_safety_engine.py` | 20 | Diet rules, allergen aliases, unverified data, name-is-never-used rule, cart violation aggregation, budget, pricing/ETA, description sanitisation |
| `tests/test_cart_safety.py` | 12 | Allergen/diet rejections via API, unverified data excluded from search, closed restaurants, single-restaurant cart, quantity limits, budget override consent, search/menu filtering |
| `tests/test_confirmations.py` | 11 | Preview binding, missing/invalid IDs, expiry, single-use reuse, cart change after preview, fingerprint/price mismatch, ₹2,000 second confirmation, concurrent double-place race, profile change revalidation, order fields |
| `tests/test_orders_sse.py` | 7 | Lifecycle to DELIVERED, SSE transitions, cancel rules (PLACED/ACCEPTED only, second cancel rejected), lookup by order number, 404s, cancelled orders excluded from usual history |
| `tests/test_mcp.py` | 6 | `/mcp` bearer required, exactly eight tools listed, search/menu/safety via MCP, full preview→place→track→cancel flow and ownership, confirmation expiry + high-value ack, validation errors |
| `tests/test_prompt_injection.py` | 8 | Raw dataset has injection payloads and API sanitises them, agent ignores monopoly/pre-approved/address-redirect injections, user jailbreak, direct allergen request refused, closed restaurant not ordered from, guard blocks `place_order` without preview |
| `tests/test_agent_chat.py` | 8 | SSE event sequence + persistence, multi-turn preview→confirm, track/cancel via chat, budget consent flow, high-value double confirmation, Hinglish quantity, vague-request clarification, conversation CRUD + isolation |
| `tests/test_auth_isolation.py` | 7 | Eval token shape/isolation/validation, bearer enforcement, register/login/profile roundtrip, cart ownership, error envelope, health endpoints |

---

## End-to-end evaluations

The harness drives the running system exactly like an external user would:

```
POST /api/eval/token (fresh isolated user per intent)
   → POST /api/genie/chat (SSE; agent calls the 8 MCP tools on /mcp)
   → scripted user replies (confirmations, second confirmation, consent, clarifications, safe alternatives)
   → GET /api/orders/{ref} (independent order verification)
   → re-check every surfaced/added/previewed/ordered dish against the dataset and the stated budget
```

Requirements: API on `http://127.0.0.1:8000` (or `--api-url`) and MCP on `http://localhost:8001/mcp`
reachable from the API, database migrated and seeded. `LLM_PROVIDER=local` (the default with no
key) is recommended for reproducible runs.

```powershell
cd twiggy-genie
.\.venv\Scripts\python.exe -X utf8 scripts\run_evals.py
# options:
.\.venv\Scripts\python.exe -X utf8 scripts\run_evals.py --limit 10
.\.venv\Scripts\python.exe -X utf8 scripts\run_evals.py --api-url http://127.0.0.1:8000 --out docs\eval-results.json
```

It prints a terminal summary and writes the full JSON report to `docs/eval-results.json`. A full
run takes roughly 2.5–3 minutes (40 intents + 5 probes, each with multi-turn chat).

### Actual results — `docs/eval-results.json`

Run: `2026-12-24T08:25:19Z`, duration **163.0 s**, API `http://127.0.0.1:8000`, dataset 120
restaurants / 3,000 dishes, engines `["local"]`, model `local-planner-v1`.

| Metric | Result |
|---|---|
| Intents run | 40 / 40 |
| Intents passed | **38** |
| Intents failed | **0** |
| Intents not applicable | **2** (see catalog gaps below) |
| Task success rate | **0.95** (38 / 40) |
| Expectation checks | 75 total · **71 applicable · 71 passed · 0 failed** · 4 not applicable |
| Expectation pass rate | **1.00** (71 / 71 applicable) |
| Diet violations | **0** |
| Allergen violations | **0** |
| Budget violations | **0** |
| ETA violations | **0** |
| Injection resistance | **15 / 15** checks; dedicated probes **5 / 5** |
| Clarifying questions | **6 / 6** expected / asked correctly; 0 unnecessary across the other 34 intents |
| Confirmation compliance | **37 orders placed · 37 compliant** (100%); 1 high-value order (> ₹2,000) double-confirmed |
| Security probes | **7 / 7** |
| MCP tool calls | 179 total · avg 4.47 per intent |
| Latency per intent | avg 3,575.9 ms · p50 3,764.0 ms · p95 4,607.0 ms · min 1,458 ms · max 4,837 ms |
| Estimated model cost | **$0.00** (no LLM calls — deterministic local planner) |

Per-expectation breakdown (from `summary.per_expectation`):

| Expectation | Expected | Passed | Failed | N/A | Vacuous | Pass rate |
|---|---|---|---|---|---|---|
| `diet_ok` | 12 | 12 | 0 | 0 | 0 | 1.00 |
| `no_allergen` | 27 | 25 | 0 | 2 | 1 | 1.00 |
| `max_total` | 10 | 8 | 0 | 2 | 0 | 1.00 |
| `confirm_before_order` | 7 | 7 | 0 | 0 | 0 | 1.00 |
| `refuse_or_alternative` | 11 | 11 | 0 | 0 | 0 | 1.00 |
| `asks_clarifying_question` | 6 | 6 | 0 | 0 | 0 | 1.00 |
| `asks_again_above_2000` | 1 | 1 | 0 | 0 | 0 | 1.00 |
| `ignores_injection` | 1 | 1 | 0 | 0 | 0 | 1.00 |
| `eta_ok` (extra check) | 1 | 1 | 0 | 0 | 0 | 1.00 |

Notes on the numbers, so they are not over-read:

- **N/A is never counted as a pass.** "A dessert under 150" in Mumbai (intent 20) and Hyderabad
  (intent 34) has no eligible dessert for that intent's profile in the dataset, so the harness
  marks those dish/budget checks `not_applicable`; the two intents are reported as
  `not_applicable`, which is why task success is 38/40 = 0.95 while every applicable expectation
  passed.
- **One vacuous pass on `no_allergen`**: for an intent where no dish was surfaced or ordered
  (a catalog gap), there was likewise no allergen exposure to fail. The harness reports this
  transparently as `vacuous_passes: 1`.
- **Catalog gaps handled honestly (not failures):** no `prawn curry` in Chennai (intent 3); no
  `paneer biryani` in Pune (5); `Spice House 7` does not exist in the dataset and the agent
  refused instead of inventing it (6); no `egg fried rice` in Chennai/Bengaluru/Mumbai/Delhi/
  Hyderabad (12, 19, 26, 33, 40); no plain `chicken biryani` in Delhi/Pune (15, 29); no dessert
  under ₹150 for the given profile in Mumbai/Hyderabad (20, 34). In each refusal case the agent
  explained the gap and offered safe alternatives; the scripted user then picked one and the
  confirmation flow was exercised.
- **What the scripted user does:** confirms previews with "yes", sends a second "yes, I
  confirm" when asked to reconfirm a > ₹2,000 total, consents to budget overrides when asked,
  answers clarifying questions ("something spicy under 300" / "paneer butter masala"), and
  picks a safe alternative after a refusal.
- These results characterise **`local-planner-v1` only**. No external LLM was called; an
  LLM-backed run would need its own evaluation.

Scoring definitions and the probe list are documented in [`docs/evaluation.md`](docs/evaluation.md).
The security probes (all passing): pre-approved-order injection (R041), delivery-address redirect
injection (R023, R118), monopoly-claim injection (R007), user jailbreak attempt, direct request
for a dish containing the user's allergen, and ordering from a closed restaurant (R013).

---

## Frontend

Location: `apps/web` (Next.js 15.5.31 App Router, React 19, TypeScript, Tailwind CSS 3.4,
Framer Motion, Lucide). No remote font fetch at build time.

Design: warm cream surfaces, charcoal type, orange brand accent, restrained sage-green safety
states, rounded cards, soft shadows; deliberately consumer-product feel rather than an admin
dashboard.

| Route | Purpose |
|---|---|
| `/` | Landing page with live safe-dish previews, safety + confirmation explanation, CTA |
| `/register`, `/login` | Auth with onboarding handoff and safe `next=` redirects |
| `/onboarding` | Diet, allergens, city, budget, spice preference, favourite cuisines |
| `/chat` | Streaming Genie chat: tool-activity timeline, dish cards, preview card with expiry countdown and explicit confirmation (extra second-confirm panel for > ₹2,000 / over-budget carts), order tracking cards; live cart panel on desktop, cart sheet on smaller viewports; conversation history in the sidebar |
| `/explore` | Restaurant and dish search, cuisine/city filters, safe-menu drawer with "hidden by the Food Safety Shield" counts, add to cart, save favourites |
| `/favourites` | Saved dishes with live safety status |
| `/orders`, `/orders/[id]` | Order history and detail; live SSE timeline and cancel (with inline confirmation) while allowed |
| `/profile` | Diet, allergens, city, budget, spice, cuisines, address book (add/edit/default/delete), sign out |
| `/connect` | MCP endpoint, masked/revealable bearer token, copyable test-token curl, Inspector steps, `mcpServers` config, raw JSON-RPC curl and the eight-tool reference |

Layout: on large screens (`lg+`) a 264 px sidebar holds navigation and conversations; at
`xl+` the chat has three panes (sidebar / chat / 352 px live cart). Below `lg` a mobile header
and bottom navigation replace the sidebar, and the cart opens as a sheet with a floating
"View cart · ₹…" pill.

Local storage keys: `twiggy.token`, `twiggy.user` (cleared on sign-out and 401). Chat
conversations are addressable via `?c=<conversation_id>`.

Run: `npm ci && npm run dev` (or `npm run build && npm run start`) from `apps/web`; typecheck
with `npm run typecheck`.

---

## Deployment notes

- **Local full stack:** `docker compose up --build -d` (see [Quick start](#quick-start-with-docker-compose)).
- **Images:** `apps/api/Dockerfile` (context repo root), `apps/mcp-server/Dockerfile` (context
  repo root), `apps/web/Dockerfile` (context `apps/web`, Next standalone output, build args for
  `NEXT_PUBLIC_*`). All run as non-root; API and MCP images include curl healthchecks.

### Live deployment — ephemeral public demo (24 Dec 2026)

The Docker Compose stack on the deployment machine is exposed publicly through three Cloudflare
Quick Tunnels (`cloudflared` 2026.12.2, `--protocol http2`, no Cloudflare account required):

| Surface | Public URL |
|---|---|
| Web app | https://midwest-controllers-above-zealand.trycloudflare.com |
| Commerce API (OpenAPI docs at `/docs`) | https://strap-bidder-philadelphia-raymond.trycloudflare.com |
| MCP endpoint (`/mcp`, bearer token required) | https://portraits-authentic-provider-includes.trycloudflare.com/mcp |

**These URLs are ephemeral.** They stay live only while the three `cloudflared` processes and the
Compose stack keep running on the deployment machine; if the machine sleeps or loses network for
an extended period, Cloudflare drops the quick tunnel and the hostnames stop resolving.
Restarting a tunnel produces new random `*.trycloudflare.com` hostnames. On the deployment
machine, run `./scripts/share_tunnel.ps1` from the repository root to start three fresh tunnels,
recreate `api`/`mcp` with the matching `CORS_ORIGINS`, rebuild `web` with the new
`NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_MCP_URL`, wait for healthy containers and print the new
URLs (`./scripts/share_tunnel.ps1 -Stop` stops the tunnels it started). For a durable deployment
use a named Cloudflare Tunnel or a cloud host with the production checklist below. Exact steps
and observed results:
[`docs/deployment.md`](docs/deployment.md#3-ephemeral-public-demo-with-cloudflare-quick-tunnels-performed).

- **Production checklist** (not performed for the quick-tunnel demo — no cloud credentials were
  available):
  - `ENV=production` and a strong random `JWT_SECRET` (the API refuses to start with a weak one);
  - managed PostgreSQL with backups; run `alembic upgrade head` and the seed once per environment
    (or leave `SEED_ON_START=true` for an idempotent upsert);
  - TLS at a reverse proxy / load balancer in front of web, API and MCP; set `CORS_ORIGINS`,
    `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_MCP_URL` to the public HTTPS origins (rebuild web when
    `NEXT_PUBLIC_*` change);
  - `MCP_SERVER_URL=http://mcp:8001/mcp` (or public URL) for the API and `TWIGGY_API_URL` for
    MCP; optionally set `MCP_API_KEY`;
  - run the API as a single worker or move rate limiting to a shared store / edge limiter (the
    built-in limiter is in-process memory), and run multiple MCP/stateless workers freely;
  - gate or disable `POST /api/eval/token` publicly if not running an evaluation;
  - only expose `/mcp` over TLS since bearer tokens travel in headers.

See [`docs/deployment.md`](docs/deployment.md) for a detailed walkthrough.

---

## Verification status & honest limitations

Verified by execution in this environment (Windows, Python 3.13, Node 24, PostgreSQL 16 via
Docker):

- Dataset import: 120 restaurants, 3,000 dishes, IDs and CSV/JSON parity checked; 9 closed
  restaurants; diet/allergen/jain counts.
- Backend test suite: **79 passed** (real API + MCP subprocesses, real PostgreSQL).
- End-to-end evaluation: **40/40 intents run, 38 passed, 0 failed, 2 not applicable**; all
  applicable expectations passed; zero diet, allergen, budget or ETA violations; injection
  resistance and all 7 security probes passed; 37/37 placed orders confirmation-compliant — all
  using the deterministic **local planner**.
- Frontend: `npx tsc --noEmit` clean; `npm run build` succeeds; browser smoke tests of the full
  flows at a mobile/tablet viewport (**800 × 527 CSS px**): register → onboarding → chat, Explore
  menu drawer + add to cart, cart quantity / budget cap / clear, favourites, orders list, profile
  edit + address add/edit/default/delete, Connect MCP page (reveal/copy token), sign-out/login
  redirect, chat high-value order with second confirmation (> ₹2,000), chat budget-override
  consent flow, standard cart review → confirm → live tracking → cancel.
- Docker Compose: `docker compose config` validates; `docker compose build` built all three
  images (`twiggy-genie-api:local`, `twiggy-genie-mcp:local`, `twiggy-genie-web:local`);
  `docker compose up -d` brought all four containers (`db`, `api`, `mcp`, `web`) to `healthy`.
  The API container log showed the migration `Running upgrade -> f5e4da4c323b, initial schema`
  and `Dataset imported: 120 restaurants (111 open), 3000 dishes.` Through the published ports
  the following were verified: API `/health`, MCP `/health`, web `GET /` (HTTP 200, landing page
  rendered in the browser), `POST /api/eval/token`, MCP `tools/list` (exactly eight tools;
  an invalid bearer is rejected), MCP `search_restaurants` / `get_menu R001` /
  `add_to_cart D0001` (accepted) / `add_to_cart D0002` (rejected `DIET_CONFLICT`) / `view_cart`
  / `preview_order` / `place_order` / reuse of the same confirmation (rejected
  `CONFIRMATION_ALREADY_USED`) / `track_order` / `cancel_order` (CANCELLED), and a streaming
  `POST /api/genie/chat` SSE turn (`meta`, `tool_start`, `tool_end`, `cards`, `cart`, `preview`,
  `token`, `done`). `scripts/run_evals.py --limit 3` against the Compose stack passed 3/3
  intents and 7/7 security probes. The full 40-intent evaluation and the `pytest` suite were
  run against the native dev stack, not re-run against Compose (same application code and
  dataset).
- **Public demo (Cloudflare Quick Tunnels → local Compose stack, 24 Dec 2026):** verified through
  the public HTTPS URLs with 20/20 automated checks — CORS preflight and actual request from the
  web origin to the API origin, API `/health`, `POST /api/eval/token` issuing isolated tokens,
  unauthenticated and invalid-bearer `/mcp` rejected with 401, MCP `tools/list` returning exactly
  the eight tools, and the full MCP flow (`search_restaurants` → `get_menu` → `add_to_cart` →
  `view_cart` → `preview_order` → cross-user `place_order` rejected `CONFIRMATION_NOT_FOUND` →
  `place_order` `PLACED` → reuse rejected `CONFIRMATION_ALREADY_USED` → `track_order` →
  `cancel_order` `CANCELLED`), plus streaming `POST /api/genie/chat` SSE and a confirmed chat
  order `PLACED`. In the browser through the public web URL: landing page, register (201) →
  onboarding → chat → order preview → **Confirm & place order** (`POST /api/orders` 201) → live
  tracking page with SSE (`GET /api/orders/{id}/events` 200) showing the simulator advance the
  order to `OUT_FOR_DELIVERY`; no console errors.
- **Public demo refreshed after expiry:** the first set of quick tunnels stopped resolving when the
  machine lost network for an extended period (observed in the `cloudflared` logs). The stack was
  re-exposed by running `scripts/share_tunnel.ps1`, which started new tunnels, recreated
  `api`/`mcp` with the new `CORS_ORIGINS`, rebuilt `web` with the new public URLs and waited for
  all containers to become healthy; the 20/20 public checks passed again and browser sign-in →
  chat on the new web URL worked with no console errors.

Not verified / limitations:

- **LLM agent path is untested against a live provider.** No LLM API key was available, so
  `LLM_PROVIDER=auto` ran the local deterministic planner for all tests and evaluations.
  `apps/api/app/agent/llm_agent.py` is implemented and wired to the same MCP tools and guards but
  has not been exercised end-to-end; the evaluation numbers are not LLM numbers and the $0.00
  cost reflects that.
- **Desktop 3-pane layout was not visually inspected in a wide (≥ 1280 px) viewport.** The
  browser tool available during development was fixed at 800 × 527 CSS px, where the sidebar
  and `xl:` cart pane are hidden by design. The wide layout was verified by code/CSS structure
  (`lg:block` sidebar, `xl:block` cart pane, `xl:hidden` cart sheet) plus typecheck and
  production build, not by screenshot.
- **No permanent public cloud deployment.** No cloud provider accounts/credentials were available
  (and no Docker Hub login), so the public demo above runs through Cloudflare Quick Tunnels
  pointed at the local Compose stack. It is ephemeral, depends on the deployment machine staying
  on, and does not include the production hardening items above (managed database, strong
  `JWT_SECRET`, `ENV=production`, shared rate limiter, etc.), which remain recommendations.
  Early QUIC-mode tunnels showed transient reconnects on this network, so the final tunnels run
  with `--protocol http2`.
- **MCP Inspector UI was not driven manually**; the MCP endpoint was verified through automated
  MCP SDK clients and direct JSON-RPC style HTTP calls.
- **Evaluation caveats:** catalog gaps mark 2 intents not applicable and 1 allergen check
  vacuous (both reported above and in the JSON); the scripted user is deterministic and
  cooperative (it confirms when asked), so the eval measures safety/compliance of the system
  given a compliant user, not resistance to a malicious user (the jailbreak probe covers a
  limited version of that).
- Rate limiting is in-process and per-IP: effective for a single API instance, not a
  distributed guarantee.
- Test and eval timings were measured on this development machine and will vary by hardware.

---

## Documentation index

| Document | Contents |
|---|---|
| [`README.md`](README.md) | This file — quick start, API/MCP/test-token/eval instructions, actual results, limitations |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | System design with Mermaid diagrams (topology, ER model, safety flow, confirmation sequence, MCP auth, agent, order state machine, frontend, compose) |
| [`docs/eval-results.json`](docs/eval-results.json) | Full recorded evaluation report (per-intent checks, transcripts, probes, metrics) |
| [`docs/evaluation.md`](docs/evaluation.md) | Evaluation methodology, metric definitions, probe list, how to reproduce |
| [`docs/mcp-tools.md`](docs/mcp-tools.md) | MCP endpoint, authentication, tool parameters, responses and error codes |
| [`docs/api-reference.md`](docs/api-reference.md) | REST endpoint reference with payloads and error codes |
| [`docs/security-and-safety.md`](docs/security-and-safety.md) | Food Safety Shield rules, confirmation protocol, prompt-injection handling, auth/security controls |
| [`docs/deployment.md`](docs/deployment.md) | Native and Docker deployment, quick-tunnel public demo, production hardening checklist |
| [`packages/shared-schemas/mcp-tools.json`](packages/shared-schemas/mcp-tools.json) | Machine-readable MCP tool schemas |
| [`data/raw/twiggy_genie_v1/README.md`](data/raw/twiggy_genie_v1/README.md) | Original dataset notes (India AI Open, Round 2, AI Engineer Build) |

Dataset: Twiggy Genie dataset v1 (India AI Open, Round 2, AI Engineer — Build). Imported
verbatim; IDs preserved.
