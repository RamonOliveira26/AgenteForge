from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from schema import OUTPUT, export
from starlette.exceptions import HTTPException

from apps.api.contracts import Event, Events, Incident, Page, Run
from apps.api.main import create_app


def test_models() -> None:
    case = Incident.model_validate({"incident_id": "INC-001", "title": "Queue",
                                    "observed_at": "2026-01-01T02:00:00+02:00"})
    assert case.model_dump(mode="json")["observed_at"] == "2026-01-01T00:00:00Z"
    run = Run(id=uuid4(), incident_id=case.incident_id, strategy="single", state="queued",
              workflow_version_id=uuid4(), version=1, created_at=case.observed_at)
    assert Run.model_validate_json(run.model_dump_json()) == run
    with pytest.raises(ValidationError):
        Incident(incident_id="INC-001", title="Bad time", observed_at=datetime(2026, 1, 1))


def test_cursor() -> None:
    for limit in (0, 101):
        with pytest.raises(ValidationError):
            Page(limit=limit)
    with pytest.raises(HTTPException):
        Page(cursor="not+valid").after()
    run = uuid4()
    rows = [Event(run_id=run, sequence=i, occurred_at=datetime.now(UTC), kind="test")
            for i in (3, 1, 2)]
    first = Events.window(rows, Page(limit=2))
    second = Events.window(rows[0:1] + rows[2:], Page(limit=2, cursor=first.next_cursor))
    assert [e.sequence for e in first.items + second.items] == [1, 2, 3]
    assert second.next_cursor is None


def test_problem() -> None:
    app = create_app()

    @app.post("/test")
    def validate(run: Run) -> Run:
        return run

    with TestClient(app) as client:
        response = client.post("/test", json={"password": "canary"},
                               headers={"X-Correlation-ID": "canary"})
        assert response.status_code == 422
        assert "canary" not in response.text
        assert response.headers["content-type"] == "application/problem+json"
        assert response.headers["x-correlation-id"] == response.json()["correlation_id"]
        assert client.get("/missing").json()["status"] == 404


def test_schema() -> None:
    assert export() == export() == OUTPUT.read_bytes()
