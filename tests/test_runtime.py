import json
import logging
import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from apps.api.main import create_app
from apps.worker.main import create_worker
from packages.core.runtime import VERSION, Settings


def test_import_offline() -> None:
    subprocess.run([sys.executable, "-c", """
import socket
def fail(*args, **kwargs):
    raise AssertionError("unexpected connection")
socket.socket.connect = fail
import apps.api.main, apps.worker.main
"""], check=True)


def test_independent_health(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="agentforge")
    config = Settings(profile="test", database_url=SecretStr("postgresql://invalid:canary@127.0.0.1:1/x"),
                      redis_url=SecretStr("redis://127.0.0.1:1"))
    with TestClient(create_app(config)) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/version").json() == {"version": VERSION}
        response = client.get("/readyz")
        assert response.status_code == 503
        assert response.json() == {"status": "unavailable"}
    assert "canary" not in caplog.text
    assert [json.loads(r.message)["event"] for r in caplog.records
            if r.name == "agentforge"] == ["started", "stopped"]


def test_profile() -> None:
    with pytest.raises(ValidationError):
        Settings(profile="production", local_demo=True)
    with pytest.raises(ValidationError):
        Settings(profile="staging", database_url=None, redis_url=None)


def test_stop(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    worker = create_worker(Settings(profile="test"))

    def finish(config: Settings) -> bool:
        signal.raise_signal(signal.SIGINT)
        return True

    old = signal.signal(signal.SIGINT, worker.shutdown)
    try:
        worker.run(finish)
    finally:
        signal.signal(signal.SIGINT, old)
    assert worker.stop.is_set()
    assert json.loads(caplog.records[-1].message)["event"] == "stopped"


def test_worker_heartbeat(tmp_path: Path) -> None:
    worker = create_worker(Settings(profile="test"))
    marker = tmp_path / "healthy"
    worker.heartbeat = marker
    states = [True, False, True]

    def probe(config: Settings) -> bool:
        current = states.pop(0)
        assert marker.exists() != current
        if not states:
            worker.stop.set()
        return current

    with patch.object(worker.stop, "wait", return_value=False):
        worker.run(probe)
    assert not marker.exists()
