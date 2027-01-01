from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from apps.api import auth, guard
from apps.api.main import create_app
from packages.core.runtime import Settings
from packages.storage.external import verify_schema
from packages.storage.lab import seed

ISSUER = "https://login.example.org/realms/approved"


def profile(**change: Any) -> Settings:
    data: dict[str, Any] = {
        "profile": "production",
        "inference": "ollama",
        "local_model": "local",
        "local_digest": "3" * 64,
        "ollama_endpoint": "http://ollama:11434",
        "database_url": "postgresql://forge_app@db.example.org/forge?sslmode=verify-full",
        "redis_url": "rediss://queue.example.org",
        "session_secret": "f" * 64,
        "oidc_issuer": ISSUER,
    }
    return Settings(**{**data, **change})


def test_no_lab_access_or_plaintext_downgrade(monkeypatch: pytest.MonkeyPatch) -> None:
    for option in (
        {"local_demo": True},
        {"lab_oidc": True},
        {"inference": "simulation"},
        {"redis_url": "rediss://queue?ssl_cert_reqs=none"},
        {"database_url": "postgresql://forge_app@db/forge"},
        {"oidc_issuer": "http://identity/realms/test"},
        {"ollama_endpoint": "http://127.0.0.1:11434"},
    ):
        with pytest.raises(ValidationError):
            profile(**option)
    with pytest.raises(PermissionError):
        seed(profile())
    with pytest.raises(PermissionError):
        verify_schema("postgresql://forge_app@db/forge?sslmode=verify-full")
    monkeypatch.delenv("AF_APPROVED_ISSUER", raising=False)
    with pytest.raises(ValueError):
        create_app(profile(oidc_issuer=""))
    with pytest.raises(ValueError):
        create_app(profile())


def test_external_login_and_session_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    public = "https://forge.example.org"
    monkeypatch.setenv("AF_APPROVED_ISSUER", ISSUER)
    monkeypatch.setattr(auth, "ORIGIN", public)
    monkeypatch.setattr(guard, "ORIGIN", public)
    monkeypatch.setattr(auth, "CALLBACK", public + "/api/v1/auth/callback")

    class Store:
        def execute(self, sql: str, args: tuple[str, ...] = ()) -> None:
            assert "login_attempts" in sql

    @contextmanager
    def store(config: Settings) -> Any:
        assert config.external
        yield Store()

    monkeypatch.setattr(auth, "connect", store)
    app = create_app(profile())
    with TestClient(app, base_url=public) as client:
        response = client.get("/api/v1/auth/login", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"].startswith(ISSUER + "/protocol/openid-connect/auth?")
        assert "Secure" in response.headers["set-cookie"]
        assert client.get("/api/v1/lab").status_code == 401
        assert client.post("/api/v1/runs", json={}, headers={"Origin": public}).status_code == 403
        assert client.get("/api/v1/auth/me").json()["authenticated"] is False
        assert client.post("/api/v1/invitations", json={}).status_code == 403
    paths = app.openapi()["paths"]
    assert not any("/showcase" in url or "/approvals" in url for url in paths)
    assert {"/api/v1/workspace", "/api/v1/runs", "/api/v1/auth/login"} <= set(paths)
