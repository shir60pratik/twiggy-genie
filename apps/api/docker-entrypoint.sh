#!/bin/sh
# Twiggy Genie API container entrypoint.
# 1. Apply Alembic migrations (idempotent).
# 2. Import the dataset with an idempotent upsert (set SEED_ON_START=false to skip).
# 3. Start the command (uvicorn app.main:app ...).
set -eu

cd /app/apps/api

echo "[entrypoint] applying database migrations (alembic upgrade head)..."
alembic upgrade head

if [ "${SEED_ON_START:-true}" = "true" ]; then
  echo "[entrypoint] importing Twiggy Genie v1 dataset (idempotent upsert)..."
  python -X utf8 -m app.seed
fi

exec "$@"
