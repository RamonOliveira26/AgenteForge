import pytest
from check_chaos import allow


def test_disruption_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    project = "af-db-123456abcdef"
    base = "http://127.0.0.1:1234"
    for args in [
        ("shared", base, "queue"),
        (project, base, "db"),
        (project, "https://example.org", "api"),
    ]:
        with pytest.raises(PermissionError):
            allow(*args)
    monkeypatch.setenv("AF_PROFILE", "production")
    with pytest.raises(PermissionError):
        allow(project, base, "worker")
