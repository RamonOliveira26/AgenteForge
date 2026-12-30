from fastapi.testclient import TestClient

from apps.api.auth import ORIGIN
from apps.api.main import create_app
from packages.core.runtime import Settings


def test_origin_and_size() -> None:
    with TestClient(create_app(Settings(profile="lab",local_demo=True,lab_oidc=True))) as client:
        assert client.get("/healthz",headers={"Host":"invalid.example"}).status_code == 400
        assert client.get("/version",headers={"Origin":"https://untrusted.invalid"}).status_code == 403
        home = client.get("/healthz",headers={"Origin":ORIGIN})
        assert home.json() == {"status":"ok"}
        assert home.headers["Access-Control-Allow-Origin"] == ORIGIN
        assert home.headers["X-Frame-Options"] == "DENY"
        assert client.post("/api/v1/runs",headers={"Origin":ORIGIN},json={}).status_code == 403
        assert client.post("/api/v1/runs",content=b"x"*65537).status_code == 413
        proof = client.get("/api/v1/csrf").json()["token"]
        client.cookies.set("af_session","other")
        assert client.post("/api/v1/runs",headers={"Origin":ORIGIN,"X-CSRF-Token":proof},
                           json={}).status_code == 403
