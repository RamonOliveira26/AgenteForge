from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from compare_load import compare
from fastapi import HTTPException
from load_report import ROUTES

from packages.storage.capacity import admit


@pytest.mark.parametrize("open_count,blocked", [(1, False), (2, True), (3, True), (None, True)])
def test_admission_skips_history_and_keeps_boundaries(
    open_count: int | None, blocked: bool
) -> None:
    tenant = uuid4()
    conn = MagicMock()
    row = None if open_count is None else {"active": open_count, "backlog": 2}
    conn.execute.return_value.fetchone.side_effect = [{"ok": True}, None, row]
    if blocked:
        with pytest.raises(HTTPException) as error:
            admit(conn, tenant)
        assert error.value.status_code == (503 if row is None else 429)
    else:
        admit(conn, tenant)
    lock, safety, capacity = conn.execute.call_args_list
    assert "emergency_controls" in safety.args[0] and safety.args[1] == (tenant, "admission")
    assert "pg_try_advisory_xact_lock" in lock.args[0]
    assert "events" not in capacity.args[0] and capacity.args[1] == (tenant, tenant)
    assert all(state in capacity.args[0] for state in ["queued", "running", "retry_wait"])


def test_absolute_goals_still_apply_to_improved_routes() -> None:
    def result(epoch: int) -> dict[str, Any]:
        rows = {key: {"count": 1010, "p95_ms": 100, "status": "PASS"} for key in ROUTES}
        return {
            "http": {"steady": rows},
            "p95_finish_ms": 10000,
            "jobs": 1010,
            "succeeded": 1010,
            "duplicates": 0,
            "k6": "k6",
            "start_ms": epoch,
        }

    left, right = result(1), result(2)
    left["http"]["steady"]["read"]["p95_ms"] = 275
    verdict = compare(left, right)
    assert verdict["status"] == "PASS" and verdict["routes"]["read"]["p95_change_ms"] == -175
    for key, value in (("duplicates", 1), ("p95_finish_ms", 10001), ("succeeded", 1009)):
        assert compare(left, {**right, key: value})["status"] == "FAIL"
    right["http"]["steady"]["admit"]["status"] = "BLOCKED"
    assert compare(left, right)["status"] == "BLOCKED"
    right["http"]["steady"]["admit"]["status"] = "FAIL"
    assert compare(left, right)["status"] == "FAIL"


@pytest.mark.parametrize("affected", [0, 1])
def test_capacity_deferral_must_be_durable_before_ack(affected: int) -> None:
    from apps.worker.investigation import defer_until_slot

    key = uuid4(), uuid4()
    db = MagicMock()
    db.execute.return_value.rowcount = affected
    assert defer_until_slot(db, key, 3) == bool(affected)
    statement, args = db.execute.call_args.args
    assert "sent_at=NULL" in statement and "complete_at IS NULL" in statement
    assert args == (*key, 3)
