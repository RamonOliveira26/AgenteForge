from pathlib import Path

import pytest
from lab import compose, setup


def test_setup(tmp_path: Path) -> None:
    path = tmp_path / "lab.env"
    setup(path)
    original = path.read_text()
    setup(path)
    assert path.read_text() == original
    values = dict(line.split("=") for line in original.splitlines())
    assert len(set(values.values())) == 4
    assert all(len(value) == 64 for value in values.values())


def test_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AF_PROFILE", "production")
    with pytest.raises(SystemExit, match="Lab profile required"):
        compose("up")
