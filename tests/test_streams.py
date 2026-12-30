from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from apps.api.streams import page
from packages.core.runtime import Settings


def test_no_missing_history() -> None:
    req = MagicMock()
    run = uuid4()
    with (
        patch("apps.api.streams.local_scope") as scope,
        patch("apps.api.streams.authorize") as auth,
    ):
        rows = scope.return_value.__enter__.return_value.execute.return_value
        rows.fetchone.return_value = {"state": "succeeded", "first": 3, "last": 6}
        rows.fetchall.return_value = [
            {"run_id": run, "sequence": n, "occurred_at": datetime.now(UTC), "kind": "step"}
            for n in (3, 4, 5, 6)
        ]
        items, terminal = page(Settings(), req, run, 2)
        assert terminal and [i.sequence for i in items] == [3, 4, 5, 6]
        for cursor, status in [(0, 410), (7, 400)]:
            with pytest.raises(HTTPException) as failure:
                page(Settings(), req, run, cursor)
            assert failure.value.status_code == status
        rows.fetchall.return_value.pop(1)
        with pytest.raises(HTTPException) as gap:
            page(Settings(), req, run, 2)
        assert gap.value.status_code == 410
        assert auth.call_count == 4
