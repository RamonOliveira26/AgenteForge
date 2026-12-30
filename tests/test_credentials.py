import logging
import secrets
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.core.credentials import Resolver, SecretRef
from packages.core.runtime import Settings


def test_scope_rotation_and_redaction(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    tenant = uuid4()
    folder = tmp_path / str(tenant) / "inference"
    folder.mkdir(parents=True)
    secret = folder / "model_key"
    marker = secrets.token_urlsafe(30)
    secret.write_text(marker)
    resolver = Resolver(tmp_path)
    ref = SecretRef(tenant,"inference","model_key")
    first = resolver.read(ref,tenant,"inference")
    assert first.get_secret_value() == marker
    assert marker not in repr(first)
    with pytest.raises(PermissionError):
        resolver.read(ref,uuid4(),"inference")
    with pytest.raises(PermissionError):
        resolver.read(ref,tenant,"evaluation")
    with pytest.raises(PermissionError):
        resolver.read(SecretRef(tenant,"inference","../other"), tenant,"inference")
    new = folder / "new"
    new.write_text(secrets.token_urlsafe(30))
    new.replace(secret)
    assert resolver.read(ref,tenant,"inference") != first
    caplog.set_level(logging.INFO)
    with TestClient(create_app(Settings(profile="lab",local_demo=True,lab_oidc=True))) as client:
        response = client.get("/api/v1/auth/login",params={"return_to":marker})
        assert response.status_code == 422
        assert marker not in response.text
        assert marker not in client.get("/openapi.json").text
        for logger in ("httpx", "httpx2"):
            logging.getLogger(logger).info("GET /callback?return_to=%s HTTP/1.1", marker)
    assert marker not in caplog.text
    assert caplog.text.count("GET /callback?[redacted] HTTP/1.1") == 2
    for path in [Path(".env.example"),Path("docs/api/openapi.json"),Path("apps/web/src/schema.d.ts")]:
        assert marker not in path.read_text(encoding="utf8")
