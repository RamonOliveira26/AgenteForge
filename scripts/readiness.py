"""A missing input is a deployment block, even when local tests passed."""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import TypeAdapter

from packages.core.readiness import Signed, Target, decision, readiness


def main() -> None:
    try:
        expected = Target.model_validate(
            {
                "environment": os.environ["AF_GATE_ENV"],
                "revision": os.environ["AF_GATE_SHA"],
                "manifest": os.environ["AF_GATE_DIGEST"],
            }
        )
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(os.environ["AF_GATE_TRUST"]))
        path = Path(os.environ["AF_GATE_REPORT"])
        items = TypeAdapter(list[Signed]).validate_json(path.read_bytes())
        results = readiness(expected, items, key, datetime.now(UTC))
        status = decision(results)
        print(json.dumps({"status": status, "checks": results}, indent=2))
    except (KeyError, OSError, ValueError):
        print(json.dumps({"status": "BLOCKED", "reason": "missing_or_invalid_input"}))
        sys.exit(2)
    if status != "PASS":
        sys.exit(1 if status == "FAIL" else 2)


if __name__ == "__main__":
    main()
