import json
import logging
from datetime import UTC, datetime
from typing import Literal, Self

import psycopg
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from redis import Redis
from redis.exceptions import RedisError

VERSION = "1.0.0.dev0"
logger = logging.getLogger("agentforge")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AF_", extra="ignore", hide_input_in_errors=True)
    profile: Literal["lab", "test", "staging", "production"] = "lab"
    database_url: SecretStr | None = None
    redis_url: SecretStr | None = None
    local_demo: bool = False
    lab_oidc: bool = False
    inference: Literal["simulation","ollama"] = "simulation"
    local_model: str = ""
    local_digest: str = ""
    ollama_endpoint: str = "http://127.0.0.1:11434"

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        if self.lab_oidc and (self.profile != "lab" or not self.local_demo):
            raise ValueError("Lab identity requires local mode")
        if self.inference=="ollama" and not (self.local_model and self.local_digest):
            raise ValueError("Local model and reviewed digest required")
        if self.profile in {"production", "staging"}:
            if self.inference=="simulation":
                raise ValueError("Simulation forbidden outside lab")
            if self.local_demo or not self.database_url or not self.redis_url:
                raise ValueError("External profiles require dedicated services without demo access")
            if not self.database_url.get_secret_value().startswith("postgresql://"):
                raise ValueError("PostgreSQL required")
            if not self.redis_url.get_secret_value().startswith("rediss://"):
                raise ValueError("TLS required")
        return self


def supported_schema(version: str | None) -> bool:
    return bool(version and len(version)==4 and version.isascii() and version.isdigit() and int(version)>=33)


def ready(settings: Settings) -> bool:
    if not settings.database_url or not settings.redis_url:
        return False
    try:
        with psycopg.connect(settings.database_url.get_secret_value(), connect_timeout=2,
                             options="-c statement_timeout=1500") as conn:
            versions=conn.execute("SELECT version_num FROM public.alembic_version LIMIT 2").fetchall()
            if len(versions)!=1 or not supported_schema(versions[0][0]):
                return False
        with Redis.from_url(settings.redis_url.get_secret_value(), socket_connect_timeout=1,
                            socket_timeout=1) as queue:
            return bool(queue.ping())
    except (psycopg.Error, RedisError, ValueError, OSError):
        return False


def log(component: str, event: str) -> None:
    logger.info(json.dumps({"time": datetime.now(UTC).isoformat(),
                            "component": component, "event": event, "version": VERSION}))
