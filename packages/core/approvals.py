import json
from hashlib import sha256
from typing import Any
from uuid import UUID


def fingerprint(args: dict[str, Any], workflow: UUID, run: UUID) -> str:
    payload = json.dumps(
        {"arguments": args, "workflow": str(workflow), "run": str(run)},
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(payload.encode()).hexdigest()
