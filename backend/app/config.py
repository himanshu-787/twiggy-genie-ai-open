import os
from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_ENV),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Twiggy Genie API"
    app_env: str = "development"
    database_url: str = "sqlite:///./twiggy_genie.db"

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_fallback_model: str = "openai/gpt-oss-20b"

    app_secret_key: str = "dev-insecure-change-me"
    token_ttl_hours: int = 72
    confirmation_ttl_seconds: int = 300
    high_value_threshold_inr: int = 2000

    backend_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    simulator_enabled: bool = True
    simulator_tick_seconds: int = 3
    order_stage_seconds: int = 12

    @property
    def is_serverless(self) -> bool:
        return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))

    @property
    def effective_backend_url(self) -> str:
        if self.backend_url and not self.backend_url.startswith("http://localhost"):
            return self.backend_url.rstrip("/")
        vercel_host = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") or os.environ.get("VERCEL_URL")
        if vercel_host:
            return f"https://{vercel_host}".rstrip("/")
        return self.backend_url.rstrip("/")

    @property
    def normalized_database_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://") and "+psycopg" not in url:
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @property
    def cors_origin_list(self) -> List[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        if self.frontend_url and self.frontend_url.strip() not in origins:
            origins.append(self.frontend_url.strip())
        return origins


@lru_cache
def get_settings() -> Settings:
    return Settings()
