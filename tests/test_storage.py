import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.api.lab import lab_routes
from apps.api.main import create_app
from packages.core.runtime import Settings
from packages.storage.lab import connect


def test_local_only() -> None:
    config = Settings(profile="test", local_demo=False)
    with TestClient(create_app(config)) as client:
        assert client.post("/api/v1/runs", json={}).status_code == 404
    with pytest.raises(PermissionError):
        connect(config)


def test_key_required() -> None:
    config = Settings(profile="lab", local_demo=True)
    assert "/api/v1/runs" not in create_app(config).openapi()["paths"]
    app = FastAPI()
    app.include_router(lab_routes(config))
    with TestClient(app) as client:
        response = client.post("/api/v1/runs", json={
            "incident_id": "INC-001", "workflow_version_id": str(uuid4()), "strategy": "multi"
        })
        assert response.status_code == 422


def test_sources() -> None:
    data = json.loads(Path("examples/incidents/lab.json").read_text(encoding="utf8"))
    assert [case["incident_id"] for case in data] == ["INC-001", "INC-002", "INC-003"]
    assert [e["id"] for e in data[0]["sources"]] == ["deploy-17", "metric-07", "log-042", "metric-09"]
    assert all(case["seed"] == 17 for case in data)
    for case in data:
        times = [e["time"] for e in case["sources"]]
        assert all(t.endswith("Z") for t in times)
        assert sorted(times) == times
