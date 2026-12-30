from typing import Any

from load_report import summarize


def test_samples_and_warmup() -> None:
    data: list[dict[str, Any]] = [
        {"phase": "warmup", "ms": 9000, "ok": False, "route": "read"}
    ] * 200
    data += [{"phase": "steady", "ms": 500, "ok": True, "route": "read"}] * 999
    assert summarize(data, "steady")["read"]["status"] == "BLOCKED"
    data.append({"phase": "steady", "ms": 200, "ok": True, "route": "read"})
    assert summarize(data, "steady")["read"]["status"] == "PASS"
    data.extend([{"phase": "steady", "ms": 800, "ok": False, "route": "read"}] * 11)
    assert summarize(data, "steady")["read"]["status"] == "FAIL"
    assert summarize(data, "steady")["admit"]["status"] == "BLOCKED"


def test_restrict_destinations(monkeypatch: Any) -> None:
    import pytest
    from check_load import require_local

    for dest in ("https://example.invalid", "http://localhost:9000", "http://127.0.0.1:8000@bad"):
        with pytest.raises(ValueError):
            require_local(dest)
    monkeypatch.setenv("AF_PROFILE", "production")
    with pytest.raises(ValueError):
        require_local("http://127.0.0.1:8100")
