from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from release_state import Conflict, Data, Pending, Scope, drive, due, incident
from tracking import atomic


def sample() -> Data:
    return {
        "version": True,
        "alerts": True,
        "isolation": True,
        "approval": True,
        "integrity": True,
        "cost": True,
        "telemetry": True,
        "effects": True,
        "available": True,
        "eligible_stalled_s": 0,
        "period_s": 300,
        "n": 100,
        "server_errors": 1,
        "read_ms": 500,
        "admit_ms": 800,
    }


def test_guardrails() -> None:
    good = sample()
    assert not incident([good] * 4)
    for key in (
        "approval",
        "isolation",
        "cost",
        "effects",
        "telemetry",
        "integrity",
        "version",
        "alerts",
    ):
        assert incident([{**good, key: False}])
    for bad in ({"eligible_stalled_s": 121}, {"server_errors": 2}):
        assert incident([{**good, **bad}])
    now = datetime.now(UTC)
    slow = {**good, "read_ms": 501, "at": now.isoformat()}
    second = {**slow, "at": (now + timedelta(minutes=5)).isoformat()}
    assert not incident([slow, {**slow, "at": (now + timedelta(seconds=45)).isoformat()}])
    assert not incident([slow, good, second]) and incident([slow, second])
    down = {**good, "available": False}
    assert not incident([down, down]) and incident([down] * 3)
    with pytest.raises(Pending):
        incident([])


def test_no_accelerated_production_or_early_success() -> None:
    now = datetime.now(UTC)
    assert due(now, now + timedelta(seconds=299), {}) is None
    assert due(now, now + timedelta(seconds=300), {}) == 300
    with pytest.raises(ValueError):
        due(now, now, {}, accelerate=60)
    with pytest.raises(Conflict):
        due(now, now + timedelta(hours=24), {})


def test_mismatch_or_skip_stops_before_effect(tmp_path: Path) -> None:
    scope = Scope(tmp_path, "0" * 40, "rehearsal", "1" * 64)

    def never(_name: str, _identity: Data) -> None:
        pytest.fail("unverified effect")

    with pytest.raises(Pending):
        drive(scope, lambda *_: None, never, resume=False, phase="R7")
    with pytest.raises(Conflict):
        drive(scope, lambda _name, data: {**data, "mode": "release"}, never, resume=False)
    with pytest.raises(Conflict):
        drive(scope, lambda *_: None, never, resume=False)
    atomic(scope.path, {**scope.read(), "configuration": "0" * 64})
    with pytest.raises(Conflict):
        scope.read()


def test_durable_samples_and_interrupted_monitor(tmp_path: Path) -> None:
    from release_monitor import record

    now = datetime.now(UTC)

    def read_at(at: datetime) -> Data:
        return {
            **sample(),
            "at": at.isoformat(),
            "phase": "live",
            "traffic_switched_at": now.isoformat(),
            "manifest": "sha256:" + "3" * 64,
            "revision": "4" * 40,
        }

    for n in (0, 100, 200, 300):
        stamp = now + timedelta(seconds=n)
        state = record(tmp_path, read_at(stamp), stamp, "job")
    assert set(state["windows"]) == {"300"} and state["status"] == "OBSERVING"
    with pytest.raises(Pending):
        record(tmp_path, read_at(stamp), stamp, "job")
    lost = now + timedelta(seconds=700)
    with pytest.raises(Conflict):
        record(tmp_path, read_at(lost), lost, "job")
