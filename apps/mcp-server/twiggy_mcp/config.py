"""MCP server configuration (environment driven)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]


def _load_dotenv() -> None:
    """Best-effort .env loader so the MCP server can be started standalone (no extra dependency)."""
    for candidate in (ROOT_DIR / ".env", ROOT_DIR / "apps" / "mcp-server" / ".env"):
        if not candidate.exists():
            continue
        try:
            for raw in candidate.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
        except OSError:
            continue


_load_dotenv()


@dataclass(frozen=True)
class McpSettings:
    api_url: str = os.environ.get("TWIGGY_API_URL") or os.environ.get("API_URL") or "http://localhost:8000"
    host: str = os.environ.get("MCP_HOST", "0.0.0.0")
    port: int = int(os.environ.get("MCP_PORT", "8001"))
    api_key: str = os.environ.get("MCP_API_KEY", "")
    timeout_seconds: float = float(os.environ.get("MCP_TIMEOUT_SECONDS", "30"))
    auth_cache_seconds: float = float(os.environ.get("MCP_AUTH_CACHE_SECONDS", "15"))
    cors_origins: str = os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")


settings = McpSettings()
