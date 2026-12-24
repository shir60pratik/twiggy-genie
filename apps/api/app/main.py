"""FastAPI application entry point for the Twiggy Genie commerce API.

Run locally:  uvicorn app.main:app --reload --port 8000   (from apps/api, with PYTHONPATH=apps/api)
"""
from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import settings
from .database import SessionLocal
from .errors import AppError
from .middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from .routers import auth, cart, catalog, eval as eval_router, genie, orders, users
from .safety_engine import SafetyError
from .services.orders import advance_simulated_orders

logger = logging.getLogger("twiggy.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _validate_production_secret() -> None:
    if settings.ENV.lower() in ("production", "prod"):
        weak = {"dev-only-secret-change-me-twiggy-genie-2026-please", "change-me", ""}
        if settings.JWT_SECRET in weak or len(settings.JWT_SECRET) < 32:
            raise RuntimeError(
                "JWT_SECRET must be set to a strong value (>= 32 chars) when ENV=production. "
                "Refusing to start with the development default."
            )


async def _simulator_loop(stop: asyncio.Event) -> None:
    """Background order-lifecycle simulator: advances PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED."""
    if not settings.SIM_ENABLED:
        return
    while not stop.is_set():
        try:
            changed = await asyncio.to_thread(_sim_tick)
            if changed:
                logger.info("order simulator advanced %s state transition(s)", changed)
        except Exception as exc:  # pragma: no cover - defensive logging
            logger.warning("order simulator tick failed: %s", exc)
        try:
            await asyncio.wait_for(stop.wait(), timeout=max(0.2, float(settings.SIM_TICK_SECONDS)))
        except asyncio.TimeoutError:
            continue


def _sim_tick() -> int:
    with SessionLocal() as db:
        return advance_simulated_orders(db)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _validate_production_secret()
    stop = asyncio.Event()
    task: asyncio.Task[Any] | None = None
    if settings.SIM_ENABLED:
        task = asyncio.create_task(_simulator_loop(stop), name="order-simulator")
    app.state.simulator_task = task
    logger.info("Twiggy Genie API started (env=%s, simulator=%s, speed=%sx)", settings.ENV, settings.SIM_ENABLED, settings.SIM_SPEED)
    try:
        yield
    finally:
        stop.set()
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        logger.info("Twiggy Genie API stopped")


app = FastAPI(
    title="Twiggy Genie API",
    version="1.0.0",
    description=(
        "AI food commerce backend: dataset-backed catalog, Food Safety Shield, confirmation-secured ordering, "
        "live order lifecycle, and the Genie agent (which drives the MCP server)."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url=None,
    openapi_url="/openapi.json",
)

# Middleware order: last added runs first. CORS outermost so error responses still carry CORS headers.
app.add_middleware(RateLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
    max_age=600,
)


# ---------------------------------------------------------------------------
# Error envelope: every error is {"error": {"code", "message", "details"}}
# ---------------------------------------------------------------------------
@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict(), headers=exc.headers or None)


@app.exception_handler(SafetyError)
async def safety_error_handler(_: Request, exc: SafetyError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = []
    for err in exc.errors():
        errors.append({"field": ".".join(str(p) for p in err.get("loc", []) if p != "body"), "message": err.get("msg", "Invalid value"), "type": err.get("type")})
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "VALIDATION_ERROR", "message": "The request contains invalid or missing fields.", "details": {"errors": errors}}},
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 401: "UNAUTHORIZED", 403: "FORBIDDEN"}.get(exc.status_code, "HTTP_ERROR")
    message = exc.detail if isinstance(exc.detail, str) else "Request failed"
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": code, "message": message, "details": {}}})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "INTERNAL_ERROR", "message": "Something went wrong on our side. Please try again.", "details": {}}},
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(catalog.router, prefix="/api")
app.include_router(cart.router, prefix="/api")
app.include_router(orders.router, prefix="/api")
app.include_router(eval_router.router, prefix="/api")
app.include_router(genie.router, prefix="/api")


@app.get("/health", tags=["health"])
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "twiggy-genie-api", "version": app.version}


@app.get("/api/health", tags=["health"])
def api_health() -> dict[str, Any]:
    db_ok = True
    try:
        from sqlalchemy import text
        from .database import engine

        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "service": "twiggy-genie-api",
        "version": app.version,
        "database": "up" if db_ok else "down",
        "llm_engine": genie.describe_engine(),
    }


@app.get("/", include_in_schema=False)
def root() -> dict[str, Any]:
    return {
        "name": "Twiggy Genie API",
        "version": app.version,
        "docs": "/docs",
        "health": "/health",
        "mcp": settings.MCP_SERVER_URL,
        "endpoints": [
            "POST /api/auth/register",
            "POST /api/auth/login",
            "GET /api/auth/me",
            "GET /api/restaurants",
            "GET /api/restaurants/{id}/menu",
            "GET /api/dishes/search",
            "GET /api/discovery",
            "GET /api/cart",
            "POST /api/cart/items",
            "POST /api/orders/preview",
            "POST /api/orders",
            "GET /api/orders/{ref}",
            "GET /api/orders/{ref}/events",
            "POST /api/orders/{ref}/cancel",
            "POST /api/eval/token",
            "POST /api/genie/chat",
        ],
    }


def _configure_windows_event_loop_policy() -> None:
    """psycopg async connections used by the MCP client work best with the selector loop on Windows."""
    if sys.platform.startswith("win"):
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined]
        except Exception:
            pass


_configure_windows_event_loop_policy()
