import httpx
import pytest
from fastapi.testclient import TestClient

from apps.readers.main import app
from packages.tools.catalog import Page, Registration, register
from packages.tools.executor import Envelope, Unavailable, invoke


def fixture() -> Envelope:
    return Envelope(
        capability=register(Registration(name="logs", purpose="Review logs", max_bytes=8192), 1),
        arguments={
            "incident_id": "INC-001",
            "start": "2026-04-01T08:00:00Z",
            "end": "2026-04-01T10:00:00Z",
        },
    )


def test_internal_contract() -> None:
    job = fixture()
    with TestClient(app) as client:
        result = client.post("/read", json=job.model_dump(mode="json"))
        assert result.status_code == 200 and result.json()["items"] == []
        unknown = job.model_dump(mode="json")
        unknown["capability"]["name"] = "anything"
        assert client.post("/read", json=unknown).status_code == 422
        assert client.post("/read", json={**unknown, "url": "external"}).status_code == 422

    def handler(req: httpx.Request) -> httpx.Response:
        assert str(req.url) == "http://readers:8120/read" and "authorization" not in req.headers
        return httpx.Response(200, json={"items": []})

    assert invoke(job, transport=httpx.MockTransport(handler)) == Page(items=[])


@pytest.mark.parametrize("case", ["timeout", "redirect", "size", "schema", "compression"])
def test_faults(case: str) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if case == "timeout":
            raise httpx.TimeoutException("synthetic")
        if case == "redirect":
            return httpx.Response(302, headers={"Location": "https://example.org/blocked"})
        if case == "size":
            return httpx.Response(200, content=b"x" * 8193)
        if case == "compression":
            return httpx.Response(200, headers={"content-encoding": "untrusted"})
        return httpx.Response(200, json={"unlisted": True})

    with pytest.raises((Unavailable, ValueError)):
        invoke(fixture(), transport=httpx.MockTransport(handler))
