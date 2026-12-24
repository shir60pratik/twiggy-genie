# syntax=docker/dockerfile:1.7
# Twiggy Genie commerce API (FastAPI). Build context = repository root:
#   docker build -f apps/api/Dockerfile -t twiggy-genie-api .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONIOENCODING=utf-8

WORKDIR /app

# curl is used by the container healthcheck; psycopg[binary] bundles libpq so no build toolchain is needed.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Application code, dataset, shared schemas and helper scripts (paths are relative to the repo root).
COPY apps/api ./apps/api
COPY apps/mcp-server ./apps/mcp-server
COPY packages ./packages
COPY data ./data
COPY scripts ./scripts

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin twiggy \
    && chmod +x /app/apps/api/docker-entrypoint.sh \
    && chown -R twiggy:twiggy /app

USER twiggy
WORKDIR /app/apps/api

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

ENTRYPOINT ["/app/apps/api/docker-entrypoint.sh"]
CMD ["python", "-X", "utf8", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
