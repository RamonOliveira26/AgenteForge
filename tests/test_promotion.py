import pytest
from oci import digest, encode
from promotion import active, approved, cutover


def test_production_requires_all_three_approvals(monkeypatch: pytest.MonkeyPatch) -> None:
    manifest = {"release": "immutable"}
    monkeypatch.setenv("AF_ENVIRONMENT", "production")
    for name in ("AF_PRODUCTION_APPROVAL", "AF_VERIFIED_STAGING_MANIFEST", "AF_MONITOR_ARMED"):
        monkeypatch.setenv(name, digest(encode(manifest)))
    approved(manifest)
    for name in ("AF_PRODUCTION_APPROVAL", "AF_VERIFIED_STAGING_MANIFEST", "AF_MONITOR_ARMED"):
        with monkeypatch.context() as m:
            m.delenv(name)
            with pytest.raises(PermissionError):
                approved(manifest)


def test_wrong_route_refuses_change() -> None:
    import json

    def k(*args: str) -> str:
        assert args[0] == "get"
        return json.dumps(
            {
                "spec": {
                    "rules": [
                        {
                            "host": "bad",
                            "http": {
                                "paths": [{"backend": {"service": {"name": "forge-blue-api"}}}]
                            },
                        }
                    ]
                }
            }
        )

    with pytest.raises(PermissionError):
        active(k, "forge.invalid")
    with pytest.raises(PermissionError):
        cutover(k, "forge.invalid", ("forge-blue", "1"), "forge-blue", 1, 1)


def test_candidate_requires_a_complete_observation_window() -> None:
    import json
    from datetime import UTC, datetime, timedelta

    from promotion import candidate_window

    start = datetime(2026, 12, 1, tzinfo=UTC)

    def stamp(n: int) -> str:
        return (start + timedelta(seconds=n)).isoformat()

    def samples(n: int, interval: int) -> str:
        return json.dumps([{"at": stamp(i * interval), "status": "PASS"} for i in range(n)])

    data = {
        **dict.fromkeys(
            ("tls", "identity", "persistence", "queue", "version", "health", "cost", "metrics"),
            "PASS",
        ),
        "probes": samples(31, 30),
        "journeys": samples(3, 445),
        "at": stamp(900),
        "traffic": "synthetic-only",
        "side": "forge-green",
    }
    now = start + timedelta(seconds=905)
    candidate_window(data, "forge-green", start, now)
    for field, wrong in [
        ("probes", samples(31, 29)),
        ("probes", samples(29, 32)),
        ("journeys", samples(2, 445)),
        ("probes", samples(31, 0)),
        ("traffic", "public"),
        ("side", "forge-blue"),
        ("queue", "FAIL"),
        ("at", stamp(950)),
    ]:
        with pytest.raises(PermissionError):
            candidate_window({**data, field: wrong}, "forge-green", start, now)
