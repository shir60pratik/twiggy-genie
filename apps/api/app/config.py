"""Application configuration (environment driven, no secrets hardcoded)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT_DIR / "data" / "raw" / "twiggy_genie_v1"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(ROOT_DIR / "apps" / "api" / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- core ---
    APP_NAME: str = "Twiggy Genie API"
    ENV: str = "development"
    API_PORT: int = 8000
    DATABASE_URL: str = "postgresql+psycopg://twiggy:twiggy_dev_pw@localhost:5433/twiggy"
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # --- auth ---
    JWT_SECRET: str = "dev-only-secret-change-me-twiggy-genie-2026-please"
    JWT_EXPIRE_MINUTES: int = 60 * 24 * 7

    # --- safety / confirmation ---
    CONFIRMATION_TTL_SECONDS: int = 300
    HIGH_VALUE_THRESHOLD: float = 2000.0
    MAX_ITEM_QUANTITY: int = 20
    MAX_CART_DISTINCT_ITEMS: int = 15

    # --- pricing (rupees) ---
    GST_RATE: float = 0.05
    PACKAGING_FEE: float = 10.0
    DELIVERY_BASE_FEE: float = 15.0
    DELIVERY_PER_KM: float = 3.0
    DELIVERY_FREE_KM: float = 2.0
    DELIVERY_MAX_FEE: float = 35.0
    FREE_DELIVERY_ABOVE: float = 599.0

    # --- delivery estimate model (configurable, deterministic) ---
    TRAVEL_BASE_MINUTES: float = 3.0
    TRAVEL_SPEED_KMH: float = 20.0

    # --- order simulator ---
    SIM_ENABLED: bool = True
    SIM_SPEED: float = 30.0          # logical seconds per real second (1 = real time)
    SIM_TICK_SECONDS: float = 1.0

    # --- MCP ---
    MCP_SERVER_URL: str = "http://localhost:8001/mcp"
    MCP_TIMEOUT_SECONDS: float = 30.0

    # --- LLM (optional; local deterministic planner is the fallback) ---
    LLM_PROVIDER: str = "auto"       # auto | local | openai | groq | openrouter | gemini | ollama
    LLM_API_KEY: str = ""
    LLM_MODEL: str = ""
    LLM_BASE_URL: str = ""
    LLM_TEMPERATURE: float = 0.2
    LLM_MAX_STEPS: int = 8
    LLM_TIMEOUT_SECONDS: float = 60.0
    GENIE_TOKEN_DELAY_MS: float = 8.0   # artificial pause between streamed tokens (set 0 for fast evals)

    # --- rate limiting (in-process, per client IP) ---
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_PER_MINUTE: int = 3000
    AUTH_RATE_LIMIT_PER_MINUTE: int = 60
    EVAL_RATE_LIMIT_PER_MINUTE: int = 600
    GENIE_RATE_LIMIT_PER_MINUTE: int = 300

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
