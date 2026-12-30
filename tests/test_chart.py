import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from kube_lab import CHART, Lab, capacity, cluster


def test_full_disk_stops_before_cluster(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr("kube_lab.shutil.disk_usage", lambda path: SimpleNamespace(free=1024))
    with pytest.raises(OSError, match="Low disk space"):
        capacity()


def test_lab_separation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KUBECONFIG", "private")
    lab = Lab("af-0123456789", tmp_path)
    assert lab.env["KUBECONFIG"] == str(tmp_path / "kubeconfig")
    with pytest.raises(ValueError):
        _ = Lab("production", tmp_path).env
    monkeypatch.setenv("AF_PROFILE", "production")
    with pytest.raises(PermissionError), cluster():
        pass


def test_chart_roles() -> None:
    schema = json.loads((Path(CHART) / "values.schema.json").read_bytes())
    assert set(schema["properties"]["images"]["required"]) == {"api", "worker", "web", "migrate"}
    assert schema["additionalProperties"] is False


def test_chart_worker_requires_a_fresh_tick(tmp_path: Path) -> None:
    template = (Path(CHART) / "templates/workloads.yaml").read_text(encoding="utf8")
    (line,) = [line for line in template.splitlines() if "agentforge-worker-ready" in line]
    cmd = json.loads(line.split("command: ", 1)[1])
    cmd[0] = sys.executable
    cmd[-1] = cmd[-1].replace("/tmp/agentforge-worker-ready", "heartbeat")
    stamp = tmp_path / "heartbeat"
    for delay in (None, 0, 45, -60):
        if delay is not None:
            stamp.touch()
            moment = time.time() - delay
            os.utime(stamp, (moment, moment))
        code = subprocess.run(cmd, check=False, cwd=tmp_path, capture_output=True, timeout=10).returncode
        assert (code == 0) == (delay == 0)
