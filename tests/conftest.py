"""Pytest fixtures for the Twiggy Genie test suite.

Integration tests run against REAL server processes:
  * the FastAPI commerce API on 127.0.0.1:8123 (uvicorn subprocess)
  * the authenticated MCP server on 127.0.0.1:8124 (python subprocess)

They share the PostgreSQL database configured in the repo `.env` (or the DATABASE_URL
environment variable). The API is started with a fast order simulator and zero token delay so
multi-turn chat and lifecycle tests complete in seconds. Every test creates its own isolated
eval-token users, so tests never share carts, orders or confirmations.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterator

import httpx
import pytest
from sqlalchemy import func, select

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
MCP_DIR = ROOT / "apps" / "mcp-server"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

API_PORT = int(os.environ.get("TWIGGY_TEST_API_PORT", "8123"))
MCP_PORT = int(os.environ.get("TWIGGY_TEST_MCP_PORT", "8124"))
API_URL = f"http://127.0.0.1:{API_PORT}"
MCP_URL = f"http://127.0.0.1:{MCP_PORT}/mcp"
MCP_HEALTH_URL = f"http://127.0.0.1:{MCP_PORT}/health"
LOG_DIR = Path(os.environ.get("TEMP", "/tmp")) / "opencode" / "twiggy-test-logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)


def _base_env() -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
            "PYTHONUNBUFFERED": "1",
            # Deterministic agent engine: the local planner is always exercised in tests.
            "LLM_PROVIDER": "local",
            "LLM_API_KEY": "",
            "GENIE_TOKEN_DELAY_MS": "0",
            # Fast deterministic lifecycle simulator.
            "SIM_ENABLED": "true",
            "SIM_SPEED": "400",
            "SIM_TICK_SECONDS": "0.2",
            # Rate limits off-scale for the burst of test users.
            "RATE_LIMIT_ENABLED": "true",
            "RATE_LIMIT_PER_MINUTE": "100000",
            "AUTH_RATE_LIMIT_PER_MINUTE": "100000",
            "EVAL_RATE_LIMIT_PER_MINUTE": "100000",
            "GENIE_RATE_LIMIT_PER_MINUTE": "100000",
        }
    )
    # The test process imports the app config to talk to the DB; keep both processes aligned on .env.
    env.setdefault("PYTHONPATH", str(API_DIR))
    return env


def _wait_http(url: str, proc: subprocess.Popen, timeout: float = 45.0) -> None:
    deadline = time.time() + timeout
    last_err: Exception | None = None
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Process for {url} exited early with code {proc.returncode}")
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code == 200:
                return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        time.sleep(0.3)
    raise RuntimeError(f"Timed out waiting for {url}: {last_err}")


def _ensure_seeded() -> None:
    from app.database import SessionLocal
    from app.models import Dish, Restaurant
    from app.seed import DATA_DIR, seed_catalog

    with SessionLocal() as db:
        restaurants = int(db.scalar(select(func.count()).select_from(Restaurant)) or 0)
        dishes = int(db.scalar(select(func.count()).select_from(Dish)) or 0)
    if restaurants != 120 or dishes != 3000:
        seed_catalog(DATA_DIR, reset=False)


@pytest.fixture(scope="session")
def servers() -> Iterator[dict[str, Any]]:
    """Spawn the real API + MCP server processes for the test session."""
    _ensure_seeded()

    api_env = _base_env()
    api_env["MCP_SERVER_URL"] = MCP_URL
    api_out = open(LOG_DIR / "api.out.log", "wb")
    api_err = open(LOG_DIR / "api.err.log", "wb")
    api_proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(API_PORT), "--log-level", "warning"],
        cwd=str(API_DIR),
        env=api_env,
        stdout=api_out,
        stderr=api_err,
    )

    mcp_env = _base_env()
    mcp_env.update(
        {
            "TWIGGY_API_URL": API_URL,
            "MCP_HOST": "127.0.0.1",
            "MCP_PORT": str(MCP_PORT),
            "MCP_API_KEY": "",
            "MCP_AUTH_CACHE_SECONDS": "0",
        }
    )
    mcp_out = open(LOG_DIR / "mcp.out.log", "wb")
    mcp_err = open(LOG_DIR / "mcp.err.log", "wb")
    mcp_proc: subprocess.Popen | None = None
    try:
        _wait_http(f"{API_URL}/api/health", api_proc)
        mcp_proc = subprocess.Popen(
            [sys.executable, "-X", "utf8", "main.py"],
            cwd=str(MCP_DIR),
            env=mcp_env,
            stdout=mcp_out,
            stderr=mcp_err,
        )
        _wait_http(MCP_HEALTH_URL, mcp_proc)
        yield {"api_url": API_URL, "mcp_url": MCP_URL, "api_proc": api_proc, "mcp_proc": mcp_proc}
    finally:
        for proc in (mcp_proc, api_proc):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
        for fh in (api_out, api_err, mcp_out, mcp_err):
            try:
                fh.close()
            except Exception:  # noqa: BLE001
                pass


@pytest.fixture(scope="session")
def api_url(servers: dict[str, Any]) -> str:
    return servers["api_url"]


@pytest.fixture(scope="session")
def mcp_url(servers: dict[str, Any]) -> str:
    return servers["mcp_url"]


@pytest.fixture(scope="session")
def eval_token(api_url: str) -> Callable[..., str]:
    """Factory: eval_token(diet, allergens, city, budget) -> bearer token for a fresh isolated user."""

    def _make(diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru", budget: float | None = None) -> str:
        r = httpx.post(
            f"{api_url}/api/eval/token",
            json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
            timeout=30.0,
        )
        assert r.status_code == 200, f"eval token failed: {r.status_code} {r.text[:300]}"
        body = r.json()
        assert set(body.keys()) == {"token"}
        return body["token"]

    return _make


@pytest.fixture()
def client(api_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=api_url, timeout=30.0) as c:
        yield c


@pytest.fixture()
def db():
    """Short-lived SQLAlchemy session for test-side inspection / tampering (expiry, fingerprints)."""
    from app.database import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
