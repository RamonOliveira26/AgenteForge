import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from apps.api.main import create_app
from packages.core.runtime import Settings


def test_session_guards() -> None:
    with TestClient(create_app(Settings(profile="lab", local_demo=True, lab_oidc=True))) as client:
        assert client.get("/api/v1/lab").status_code == 401
        assert client.get("/api/v1/auth/callback?state=wrong&code=x").status_code == 400
        assert client.get("/api/v1/auth/login?return_to=https://example.invalid").status_code == 422
        assert client.post("/api/v1/auth/logout").status_code == 403
        assert not client.get("/api/v1/auth/me").json()["authenticated"]


def test_reject_lab_credentials() -> None:
    with pytest.raises(ValidationError):
        Settings(profile="production", local_demo=False, lab_oidc=True)
