# syntax=docker/dockerfile:1.7
# Twiggy Genie MCP server (official MCP Python SDK, Streamable HTTP at /mcp).
# Build context = repository root:
#   docker build -f apps/mcp-server/Dockerfile -t twiggy-genie-mcp .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONIOENCODING=utf-8

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY apps/mcp-server ./apps/mcp-server
COPY packages ./packages

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin twiggy \
    && chown -R twiggy:twiggy /app

USER twiggy
WORKDIR /app/apps/mcp-server

ENV MCP_HOST=0.0.0.0 \
    MCP_PORT=8001 \
    TWIGGY_API_URL=http://api:8000

EXPOSE 8001
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8001/health || exit 1

CMD ["python", "-X", "utf8", "main.py"]
