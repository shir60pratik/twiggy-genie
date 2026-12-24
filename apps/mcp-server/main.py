"""Entry point for the Twiggy Genie MCP server.

Run locally (from repo root, with the project venv):
    python apps/mcp-server/main.py
or:
    uvicorn twiggy_mcp.app:app --app-dir apps/mcp-server --port 8001
"""
from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Allow running as a plain script: `python apps/mcp-server/main.py`
sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn  # noqa: E402

from twiggy_mcp.api_client import close_client  # noqa: E402
from twiggy_mcp.app import app as mcp_asgi_app  # noqa: E402
from twiggy_mcp.config import settings  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("twiggy.mcp")


@asynccontextmanager
async def app(scope, receive, send):  # type: ignore[no-untyped-def]
    # Thin lifespan wrapper so the shared HTTP client is closed on shutdown.
    if scope["type"] == "lifespan":
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await close_client()
                await send({"type": "lifespan.shutdown.complete"})
                return
    else:
        await mcp_asgi_app(scope, receive, send)


if __name__ == "__main__":
    logger.info("Starting Twiggy Genie MCP server on %s:%s (API: %s)", settings.host, settings.port, settings.api_url)
    uvicorn.run(mcp_asgi_app, host=settings.host, port=settings.port, log_level="info")
