from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from packages.storage.capacity import admit, measure


def test_tenant_queue_estimates() -> None:
    org = uuid4()
    c = MagicMock()
    cursor = c.execute.return_value
    cursor.fetchone.side_effect = [
        {"running": 1, "pending": 0, "oldest_seconds": None, "observed": None},
        {"concurrency": 2, "backlog": 10},
        {"running": 2, "pending": 2, "oldest_seconds": 18, "observed": 6},
        {"concurrency": 2, "backlog": 10},
    ]
    assert measure(c, org).estimate_seconds is None
    assert measure(c, org).estimate_seconds == 12
    assert all(args[0][1][0] == org for args in c.execute.call_args_list)


def test_admission_contention() -> None:
    c = MagicMock()
    c.execute.return_value.fetchone.return_value = {"ok": False}
    with pytest.raises(HTTPException) as err:
        admit(c, uuid4())
    assert err.value.status_code == 429
