import json
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import rollback
from promotion import Command
from rollback import compatible, reverse, validate_observation, verify_side


@pytest.mark.parametrize("version", ["0032", "0034", "0033\n", ""])
def test_incompatible_schema(version: str) -> None:
    with pytest.raises(PermissionError):
        compatible(version, ["0033"])
    compatible("0033", ["0033"])


def test_inconsistent_plan_cannot_touch_cluster(tmp_path: Path) -> None:
    def refused(*args: str) -> str:
        raise AssertionError(args)

    with pytest.raises(PermissionError):
        reverse(
            refused,
            "forge.invalid",
            {"candidate": "forge-blue", "prior": "forge-blue", "prior_workers": 1},
            tmp_path / "receipt",
            lambda *_: pytest.fail("unexpected check"),
        )
    with pytest.raises(ValueError):
        verify_side(refused, "forge-blue", {"api": "latest"})


def test_live_observation_matches_target_before_mutation() -> None:
    now = datetime.now(UTC)
    plan = {"manifest": "approved", "schema": "0033"}
    state = {**plan, "side": "forge-blue", "at": now.isoformat()}
    validate_observation(state, plan, "forge-blue", now)
    for change in (
        {"schema": "0034"},
        {"side": "forge-green"},
        {"manifest": "other"},
        {"at": (now - timedelta(minutes=2)).isoformat()},
        {"at": (now + timedelta(seconds=1)).isoformat()},
    ):
        with pytest.raises(PermissionError):
            validate_observation({**state, **change}, plan, "forge-blue", now)


def test_recovery_resumes_after_traffic_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blue, green = "forge-blue", "forge-green"
    plan = {
        "prior": blue,
        "candidate": green,
        "prior_workers": 1,
        "schema": "0033",
        "supported": ["0033"],
        "images": {},
        "stable_images": {},
    }
    receipt = tmp_path / "incident.json"
    routes = [green]
    pools: list[tuple[str, int]] = []
    actions: list[tuple[str, ...]] = []

    def k(*args: str) -> str:
        actions.append(args)
        return ""

    def switch(cmd: Command, host: str, old: str, new: str, rv: str) -> None:
        assert old == routes[-1] and rv == str(len(routes))
        routes.append(new)

    monkeypatch.setattr(rollback, "exclusive", lambda _: nullcontext())
    monkeypatch.setattr(rollback, "active", lambda *_: (routes[-1], str(len(routes))))
    monkeypatch.setattr(rollback, "switch", switch)
    monkeypatch.setattr(rollback, "verify_side", lambda *_: None)
    monkeypatch.setattr(rollback, "workers", lambda _, side, n: pools.append((side, n)))

    def interrupt(side: str) -> None:
        if side == blue:
            raise TimeoutError("Probe interrupted")

    def incompatible(side: str) -> None:
        compatible("0034", ["0033"])

    with pytest.raises(PermissionError):
        reverse(k, "forge.invalid", plan, receipt, interrupt, observe=incompatible)
    assert routes == [green] and not pools and not actions and not receipt.exists()
    with pytest.raises(TimeoutError):
        reverse(k, "forge.invalid", plan, receipt, interrupt)
    assert json.loads(receipt.read_bytes())["status"] == "DRAINED"
    assert routes == [green, "maintenance", blue] and pools == [(green, 0), (blue, 1)]
    prior = actions.copy()
    verified: list[str] = []
    reverse(k, "forge.invalid", plan, receipt, verified.append)
    result = receipt.read_bytes()
    reverse(k, "forge.invalid", plan, receipt, verified.append)
    assert verified == [blue, blue] and json.loads(result)["status"] == "ROLLED_BACK"
    assert (
        receipt.read_bytes() == result and actions == prior and len(routes) == 3 and len(pools) == 2
    )
    routes.append(green)
    with pytest.raises(PermissionError, match="Route drift"):
        reverse(k, "forge.invalid", plan, receipt, verified.append)
