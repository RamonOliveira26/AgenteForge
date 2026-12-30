from pathlib import Path

import pytest

from evals.benchmark import run, schedule


def test_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert schedule(["a", "b"])[:4] == [
        (0, "a", "single"),
        (0, "a", "multi"),
        (0, "b", "multi"),
        (0, "b", "single"),
    ]
    first = run("dev", None, 3)
    assert first["count"] == 3 and not first["complete"]
    second = run("dev", None, None)
    assert second["count"] == 108 and second["complete"]
    assert second["scores"]["paired_cause_difference"]["ci95"] == [0, 0]
    assert run("dev", None, None)["count"] == 108
