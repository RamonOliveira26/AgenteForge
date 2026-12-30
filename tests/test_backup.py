import json
import secrets
from datetime import UTC, datetime, timedelta
from ipaddress import ip_network
from pathlib import Path

import pytest
from backup import PARTS, pack, rotate, unpack
from check_recovery import recovery_compose
from cryptography.exceptions import InvalidTag


def test_restore_without_edge_network(tmp_path: Path) -> None:
    path = tmp_path / "restore.json"
    recovery_compose(path)
    spec = json.loads(path.read_bytes())
    assert set(spec["networks"]) == {"lab", "evidence", "actions"}
    assert all(net["internal"] for net in spec["networks"].values())
    blocks = [ip_network(net["ipam"]["config"][0]["subnet"]) for net in spec["networks"].values()]
    assert all(block.is_private and block.prefixlen == 28 for block in blocks)
    assert len(set(blocks)) == 3
    assert "api" not in spec["services"]
    assert all(not service.get("ports") for service in spec["services"].values())
    assert "${APP_PASSWORD" in spec["services"]["worker"]["environment"]["AF_DATABASE_URL"]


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
