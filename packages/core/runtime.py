import json
import logging
import re
from datetime import UTC, datetime
from typing import Literal, Self
from urllib.parse import urlsplit

import psycopg
from psycopg.conninfo import conninfo_to_dict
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

    oidc_issuer: str = ""
    session_secret: SecretStr | None = None

    @property
    def external(self) -> bool:
        return self.profile in {"production", "staging"}

    @property
    def identity(self) -> bool:
        return self.lab_oidc or (self.external and bool(self.oidc_issuer))

    @property
    def operational(self) -> bool:
        return self.external or (self.profile=="lab" and self.local_demo)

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
            db = conninfo_to_dict(self.database_url.get_secret_value())
            if db.get("user")!="forge_app" or db.get("sslmode")!="verify-full" or not db.get("host"):
                raise ValueError("Dedicated TLS database runtime role required")
            cache=urlsplit(self.redis_url.get_secret_value())
            if not cache.hostname or cache.query or cache.fragment:
                raise ValueError("Invalid Redis endpoint")
            if self.ollama_endpoint!="http://ollama:11434" or not re.fullmatch("[a-f0-9]{64}",self.local_digest):
                raise ValueError("In-cluster pinned model required")
            if self.oidc_issuer and not re.fullmatch(r"https://(?:[a-z0-9-]+\.)+[a-z]{2,63}/realms/[a-zA-Z0-9_-]+",self.oidc_issuer):
                raise ValueError("Invalid Keycloak issuer")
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
