"""Authenticated, short-lived recovery set for a quiesced synthetic lab."""

import base64
import json
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = b"agentforge-backup-v1"
PARTS = {"database", "tickets", "journal"}


def pack(directory: Path, key: bytes, parts: dict[str, bytes], now: datetime) -> Path:
    if set(parts) != PARTS or not all(parts.values()):
        raise ValueError("Incomplete snapshot")
    if not now.tzinfo:
        raise ValueError("Expected absolute time")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    nonce = secrets.token_bytes(12)
    raw = json.dumps(
        {
            "created": now.isoformat(),
            "parts": {k: base64.b64encode(v).decode() for k, v in parts.items()},
        }
    ).encode()
    data = nonce + AESGCM(key).encrypt(nonce, raw, FORMAT)
    filename = directory / (str(UUID(bytes=secrets.token_bytes(16))) + ".afbackup")
    with filename.open("xb") as stream:
        stream.write(data)
    return filename


def unpack(file: Path, key: bytes) -> tuple[datetime, dict[str, bytes]]:
    blob = file.read_bytes()
    raw = json.loads(AESGCM(key).decrypt(blob[:12], blob[12:], FORMAT))
    parts = {k: base64.b64decode(v, validate=True) for k, v in raw["parts"].items()}
    if set(parts) != PARTS:
        raise ValueError("Unknown recovery bundle")
    return datetime.fromisoformat(raw["created"]), parts


def rotate(directory: Path, key: bytes, now: datetime, days: int, *, apply: bool = False) -> int:
    if not 1 <= days <= 365 or not now.tzinfo:
        raise ValueError("Invalid retention")
    selected = []
    for file in directory.glob("*.afbackup"):
        if file.is_symlink() or file.resolve().parent != directory.resolve():
            raise ValueError("Unexpected backup path")
        created, _ = unpack(file, key)
        if created + timedelta(days=days) <= now:
            selected.append(file)
    if apply:
        for target in selected:
            target.unlink()
    return len(selected)
