# Deployment guide

Two supported ways to run Twiggy Genie: **Docker Compose** (all four services) or **native
processes** (PostgreSQL + uvicorn API + MCP server + Next.js). The Compose stack is the
reference deployment artifact. No cloud provider account or credential was available, so no
permanent cloud environment was provisioned; instead the local Compose stack was exposed
publicly through Cloudflare Quick Tunnels for an ephemeral demo (section 3). The production
checklist in section 4 is guidance rather than a record of a performed deployment.

## 1. Docker Compose stack

Requirements: Docker Engine / Docker Desktop with Compose v2.

```bash
cd twiggy-genie
cp .env.example .env        # optional: edit secrets/ports
docker compose up --build -d
docker compose ps
```

Services created by `docker-compose.yml` (project name `twiggy-genie`):

| Service | Image | Container port → host | Healthcheck | Notes |
|---|---|---|---|---|
| `db` | `postgres:16-alpine` | 5432 → `${POSTGRES_PORT:-5432}` | `pg_isready` | Named volume `twiggy-genie_twiggy_pgdata` (declared as `twiggy_pgdata`) |
| `api` | `twiggy-genie-api:local` (build context `.`, `apps/api/Dockerfile`) | 8000 → `${API_PORT:-8000}` | `GET /health` (curl) | Entrypoint runs `alembic upgrade head`, then `python -X utf8 -m app.seed` unless `SEED_ON_START=false`, then uvicorn. Non-root uid 10001. |
| `mcp` | `twiggy-genie-mcp:local` (build context `.`, `apps/mcp-server/Dockerfile`) | 8001 → `${MCP_PORT:-8001}` | `GET /health` (curl) | `TWIGGY_API_URL=http://api:8000`; non-root uid 10001 |
| `web` | `twiggy-genie-web:local` (build context `./apps/web`) | 3000 → `${WEB_PORT:-3000}` | `GET /` (wget) | Next.js standalone output, `node:22-alpine`, non-root uid 10001; waits for `api` healthy |

Startup order: `db` healthy → `api` starts (migrate + seed) → `api` healthy → `mcp` starts and
`web` starts. The API talks to MCP at `http://mcp:8001/mcp`.

### Compose environment

`docker-compose.yml` reads `.env` from the repository root for interpolation. Values that
differ from the native setup:

| Variable | Compose value |
|---|---|
| `DATABASE_URL` (for `api`) | `postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}` |
| `MCP_SERVER_URL` (for `api`) | `http://mcp:8001/mcp` |
| `TWIGGY_API_URL` (for `mcp`) | `http://api:8000` |
| `NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_MCP_URL` (build args for `web`) | `${NEXT_PUBLIC_API_URL:-http://localhost:8000}` / `${NEXT_PUBLIC_MCP_URL:-http://localhost:8001/mcp}` |

`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` (host port, default 5432 —
set 5433 if a local Postgres owns 5432), `WEB_PORT`, `SEED_ON_START`, `MCP_AUTH_CACHE_SECONDS`,
`GENIE_TOKEN_DELAY_MS` are documented in `.env.example`.

### Build notes

- `NEXT_PUBLIC_*` variables are inlined into the client bundle at **build time**. To change
  them, rebuild: `docker compose build web --build-arg NEXT_PUBLIC_API_URL=… --build-arg NEXT_PUBLIC_MCP_URL=…`
  (or set them in `.env` and run `docker compose build web`).
- `api` and `mcp` images install `requirements.txt` (pinned) on `python:3.13-slim` with `curl`
  for healthchecks; `psycopg[binary]` bundles libpq so no compiler is needed.
- `.dockerignore` (repo root) excludes `.venv`, `apps/web`, `tests`, `docs`, `node_modules`,
  `.next`, env files and logs from the API/MCP build contexts. `apps/web/.dockerignore` excludes
  `node_modules`, `.next`, local env files.

### Operations

```bash
docker compose ps                         # status / health
docker compose logs -f api                # entrypoint, migrations, seed, requests
docker compose exec api alembic current   # migration state
docker compose exec api python -X utf8 -m app.seed --reset   # wipe + re-import (also clears commerce data)
docker compose restart api                # restart a single service
docker compose down                       # stop, keep data volume
docker compose down -v                    # stop and delete the database volume
```

Re-running `docker compose up -d` is safe: migrations are idempotent and the seed upserts by ID.
The seed can be skipped with `SEED_ON_START=false` (e.g. when an external job owns data import).

### Observed verification in this environment

(to be read together with README "Verification status"):

- `docker compose config --quiet` passes; services `db`, `api`, `mcp`, `web`.
- `docker compose build` built all three images (`twiggy-genie-api:local`,
  `twiggy-genie-mcp:local`, `twiggy-genie-web:local`).
- `docker compose up -d` brought all four containers to `healthy`; the API log showed
  `Running upgrade -> f5e4da4c323b, initial schema` and
  `Dataset imported: 120 restaurants (111 open), 3000 dishes.`
- Smoke-tested through the published ports: `GET /health` (API and MCP), `GET /` (web 200),
  `POST /api/eval/token`, MCP `tools/list` (eight tools) with both valid and invalid bearer
  tokens, MCP `search_restaurants` → `get_menu` → `add_to_cart` (safe dish accepted, non-veg
  dish rejected with `DIET_CONFLICT`) → `view_cart` → `preview_order` → `place_order` → reused
  confirmation rejected with `CONFIRMATION_ALREADY_USED` → `track_order` → `cancel_order`
  (`CANCELLED`), and a streaming `POST /api/genie/chat` turn over SSE.
- `scripts/run_evals.py --limit 3` against the Compose stack passed 3/3 intents and 7/7 security
  probes.
- The full 40-intent evaluation and the 79-test `pytest` suite were run against the native dev
  stack (PostgreSQL on 5433), not re-run against Compose, because the application code and
  dataset are identical.

## 2. Native deployment (without Compose for the apps)

See README "Native development setup". In short:

1. PostgreSQL 16 with a dedicated database and user.
2. `pip install -r requirements.txt` into a Python 3.13 virtualenv.
3. `alembic upgrade head` from `apps/api` with `DATABASE_URL` pointing at the database.
4. `python -X utf8 scripts/seed.py` (or `python -X utf8 -m app.seed` from `apps/api`).
5. Run the API: `uvicorn app.main:app --host 0.0.0.0 --port 8000` (from `apps/api`).
6. Run the MCP server: `python -X utf8 main.py` (from `apps/mcp-server`) with
   `TWIGGY_API_URL` pointing at the API.
7. Set `MCP_SERVER_URL` for the API to the MCP endpoint reachable from the API process.
8. Build and run the web app: `npm ci && npm run build && npm run start` from `apps/web`,
   with `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_MCP_URL` set to the **public** URLs before
   `npm run build`.

## 3. Ephemeral public demo with Cloudflare Quick Tunnels (performed)

With no cloud provider credentials available, the local Compose stack was exposed publicly on
24 Dec 2026 using three account-less Cloudflare Quick Tunnels (`cloudflared` 2026.12.2,
`--protocol http2`), one per service, so the real web app, API and `/mcp` endpoint are reachable
over HTTPS:

| Surface | Local target | Public URL (current tunnels) |
|---|---|---|
| Web | `http://localhost:3000` | https://midwest-controllers-above-zealand.trycloudflare.com |
| API | `http://localhost:8000` | https://strap-bidder-philadelphia-raymond.trycloudflare.com |
| MCP | `http://localhost:8001` | https://portraits-authentic-provider-includes.trycloudflare.com/mcp |

These are the hostnames of the **second** tunnel set (created 2026-12-24 ~13:51 UTC). The first
set (started ~11:11 UTC) stopped resolving after the machine lost network for an extended period
and `cloudflared` logged `Register tunnel error … "Unauthorized: Tunnel not found"`; the stack was
re-exposed with fresh tunnels.

> **Ephemeral:** quick-tunnel hostnames are random, have no uptime guarantee, and stop working
> when the `cloudflared` processes or the Compose stack stop, or when the machine sleeps / loses
> network for an extended period (observed once, see above). Restarting a tunnel yields new
> hostnames; re-run the automation script or repeat steps 3–6 below, and update the URLs quoted
> in README. Use a named Cloudflare Tunnel or a cloud host plus the production checklist
> (section 4) for a durable URL.

### Procedure

On the deployment machine this is automated by **`scripts/share_tunnel.ps1`** (run from the
repository root, with the Compose stack already up):

```powershell
./scripts/share_tunnel.ps1          # start fresh tunnels, update CORS + rebuild web, print URLs
./scripts/share_tunnel.ps1 -Stop    # stop the tunnels started by the last run
```

The script downloads `cloudflared` 2026.12.2 to `%TEMP%\opencode\cloudflared.exe` if missing,
stops tunnels saved from a previous run, starts one HTTP/2 quick tunnel per service, recreates
`api`/`mcp` with the new web origin in `CORS_ORIGINS`, rebuilds `web` with the new
`NEXT_PUBLIC_API_URL`/`NEXT_PUBLIC_MCP_URL`, waits for containers to report `healthy`, tests
public reachability and stores state/logs under `%TEMP%\twiggy-genie-tunnels\`.

Manual equivalent:

1. Start the stack: `docker compose up -d` (see section 1) and confirm all four containers are
   healthy.
2. Download `cloudflared` outside the repository (e.g. `%TEMP%\opencode\cloudflared.exe`) and
   check `cloudflared --version`.
3. Start one tunnel per service, keeping each process running:
   `cloudflared tunnel --url http://localhost:8000 --no-autoupdate --protocol http2` (and the
   same for `http://localhost:8001` and `http://localhost:3000`). Each prints its
   `https://<random>.trycloudflare.com` URL.
4. Recreate `api` and `mcp` with `CORS_ORIGINS` including the web tunnel origin:
   `CORS_ORIGINS="http://localhost:3000,http://127.0.0.1:3000,https://<web-host>" docker compose up -d --force-recreate api mcp`
   (PowerShell: `$env:CORS_ORIGINS="…"; docker compose up -d --force-recreate api mcp`). The
   agent's own MCP calls stay on the internal `http://mcp:8001/mcp` network and are unaffected.
5. Rebuild `web` with the public API/MCP URLs baked in:
   `NEXT_PUBLIC_API_URL=https://<api-host> NEXT_PUBLIC_MCP_URL=https://<mcp-host>/mcp docker compose build web && docker compose up -d web`.
6. Verify through the public URLs (see below).

### Observed verification (24 Dec 2026)

- `cloudflared` 2026.12.2 in HTTP/2 mode. (An initial QUIC-mode run showed transient
  `timeout: no recent network activity` reconnects on this network, including one failed browser
  preflight; the HTTP/2 tunnels were stable during testing.)
- All four Compose containers healthy; the rebuilt web bundle contained the two tunnel URLs
  (`NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_MCP_URL`).
- 20/20 automated checks against the public URLs passed: CORS preflight (`OPTIONS`) and actual
  `POST /api/eval/token` from the web origin, API `/health`, two isolated eval tokens,
  unauthenticated and invalid-bearer `/mcp` → 401, MCP `tools/list` = the eight exact tools,
  `search_restaurants` → `get_menu` → `add_to_cart` → `view_cart` → `preview_order` → cross-user
  `place_order` rejected (`CONFIRMATION_NOT_FOUND`) → `place_order` `PLACED` → reuse rejected
  (`CONFIRMATION_ALREADY_USED`) → `track_order` → `cancel_order` `CANCELLED`, and streaming
  `POST /api/genie/chat` (turn 1: `cards`, `cart`, `preview`, `tool_start`, `tool_end`, `token`,
  `meta`, `done`; turn 2 "yes": order `PLACED`).
- Browser through the public web URL: landing page, register (`POST /api/auth/register` 201),
  onboarding (`PATCH /api/users/me` 200), chat with a live order preview, **Confirm & place
  order** (`POST /api/orders` 201) → tracking page `/orders/<id>` with SSE
  (`GET /api/orders/<id>/events` 200) showing the simulator advance the order to
  `OUT_FOR_DELIVERY`; no console errors.
- **Refresh after expiry (second tunnel set):** after the first set stopped resolving,
  `scripts/share_tunnel.ps1` was run end-to-end (new tunnels, `api`/`mcp` recreated with the new
  `CORS_ORIGINS`, `web` rebuilt with the new public URLs, all containers healthy). The rebuilt web
  bundle contained the new API/MCP tunnel URLs; the 20/20 automated public checks passed again;
  and a browser session on the new web URL signed in (`POST /api/auth/login` 200) and chatted
  with a live preview ("Something spicy for dinner under ₹300, no peanuts" → 3 MCP steps →
  preview with **Confirm & place order**) with no console errors.
- Not exercised through the public URLs: the full 40-intent evaluation suite, the MCP Inspector
  UI, the LLM agent engine, and any non-default ports/hosts.

## 4. Production hardening checklist

Not performed in this environment (no cloud accounts/credentials). Recommended before exposing
Twiggy Genie publicly for real:

**Secrets & config**

- Set `ENV=production` and a strong random `JWT_SECRET` (the API refuses to start with the
  default/weak secret in production).
- Use a secrets manager or platform secret store; never commit `.env`.
- Set `CORS_ORIGINS` to the exact public web origins; rebuild the web image with public HTTPS
  `NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_MCP_URL`.
- Decide on `MCP_API_KEY` (shared gate for `/mcp`) and keep `LLM_*` keys in the secret store.
- Disable or rate-limit `POST /api/eval/token` at the gateway if the public deployment is not
  running evaluations (it creates a user per call by design).

**Network & TLS**

- Terminate TLS at a reverse proxy / load balancer for `web`, `api` and `mcp` (bearer tokens
  travel in headers; never expose `/mcp` over plain HTTP on the public internet).
- Keep PostgreSQL on a private network with no public port; restrict security groups.
- SSE endpoints (`/api/orders/{ref}/events`, `/api/genie/chat`) need proxy buffering disabled
  and generous read timeouts (e.g. nginx `proxy_buffering off; proxy_read_timeout 120s;`).
- The MCP server runs with DNS-rebinding protection disabled (it is designed to be reached by
  container/service hostnames and is authenticated by middleware); in a public setup put it
  behind the same TLS proxy and consider enabling the SDK's transport security if you only ever
  reach it via `localhost`/allow-listed hosts.

**Data**

- Managed PostgreSQL 16 with automated backups, PITR and a restore drill. The database is the
  single source of truth for users, carts, confirmations, orders, conversations and audit logs.
- Run `alembic upgrade head` as a release step (or keep `SEED_ON_START=true` for an idempotent
  dataset upsert); take a snapshot before migrations.
- Consider moving order/audit data to a retention policy; eval users are tagged `is_eval=true`.

**Scale & reliability**

- `mcp` is stateless (Streamable HTTP, `stateless_http=True`, `json_response=True`) and scales
  horizontally behind a load balancer once auth caching is acceptable per replica.
- `api`: the built-in rate limiter is in-process memory. For more than one API replica, use a
  shared limiter at the edge/gateway (or swap `RateLimitMiddleware` for Redis). The order
  simulator is safe with multiple workers (row locks + conditional updates) but runs in every
  worker; that is harmless, only redundant.
- Run `web` as multiple replicas of the standalone Node server (`node server.js`) behind a CDN
  or proxy; static assets live in `.next/static`.
- Health endpoints for orchestrators: API `GET /health` (DB-aware on `/api/health`), MCP
  `GET /health`, web `GET /`.
- Add structured log shipping/metrics at the proxy and container runtime; the API logs to
  stdout (`uvicorn`/`twiggy.api` loggers).

**Optional LLM engine**

- To enable natural-language generation via an LLM, set `LLM_PROVIDER` (`openai`, `groq`,
  `openrouter`, `gemini`, `ollama`) plus `LLM_API_KEY`/`LLM_MODEL` (or `LLM_BASE_URL` for a
  self-hosted OpenAI-compatible endpoint). Guardrails and tool permissions remain server-side,
  but **run the evaluation harness and test suite again with the LLM engine enabled** — the
  recorded results cover the deterministic local planner only.
- Keep `LLM_PROVIDER=local` if you want fully deterministic, zero-cost behaviour.

## 5. Environment variables

See the README table for every variable, default and purpose, and `.env.example` for the
template.
