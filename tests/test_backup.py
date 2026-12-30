import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from backup import PARTS, pack, rotate, unpack
from cryptography.exceptions import InvalidTag


def test_sealed_set(tmp_path: Path) -> None:
    key = secrets.token_bytes(32)
    now = datetime.now(UTC)
    parts = {k: b"synthetic-private-value" for k in PARTS}
    copy = pack(tmp_path, key, parts, now)
    assert parts["tickets"] not in copy.read_bytes()
    assert unpack(copy, key) == (now, parts)
    assert rotate(tmp_path, key, now + timedelta(days=2), 3) == 0
    assert rotate(tmp_path, key, now + timedelta(days=4), 3) == 1 and copy.exists()
    other = pack(tmp_path, key, parts, now + timedelta(days=2))
    assert rotate(tmp_path, key, now + timedelta(days=4), 3, apply=True) == 1 and other.exists()
    other.write_bytes(other.read_bytes()[:-1])
    with pytest.raises(InvalidTag):
        unpack(other, key)
    with pytest.raises(ValueError):
        pack(tmp_path, key, {}, now)
