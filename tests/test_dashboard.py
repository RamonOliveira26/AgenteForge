from datetime import UTC, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from apps.api.dashboard import window


def test_closed_window() -> None:
    end = datetime(2026, 1, 1, 12, tzinfo=UTC)
    start = (end - timedelta(hours=1)).astimezone(timezone(timedelta(hours=-3)))
    assert window(start, end) == (end - timedelta(hours=1), end)
    for invalid in [end, end - timedelta(days=32), start.replace(tzinfo=None)]:
        with pytest.raises(HTTPException):
            window(invalid, end)
