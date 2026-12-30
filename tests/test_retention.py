from typing import cast
from uuid import uuid4

import pytest

from packages.storage.retention import batch
from packages.storage.usage import Connection


@pytest.mark.parametrize("limit", [0, 501])
def test_bound_before_access(limit: int) -> None:
    with pytest.raises(ValueError):
        batch(cast(Connection, None), uuid4(), uuid4(), limit=limit)
