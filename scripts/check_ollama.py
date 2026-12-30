"""One explicit local generation. Never pull or select a model implicitly."""

import json
import os
from pathlib import Path
from time import monotonic

from packages.models.base import Request
from packages.models.ollama import Ollama


def main() -> None:
    name = os.getenv("AF_LOCAL_MODEL", "")
    digest = os.getenv("AF_LOCAL_DIGEST", "")
    if not name or not digest:
        raise SystemExit("Local weights and reviewed digest required")
    provider = Ollama(name, digest)
    inventory = provider.probe()
    sample = json.loads(Path("examples/incidents/lab.json").read_text(encoding="utf8"))[0]
    result = provider.generate(
        Request(
            "Summarize the synthetic incident as JSON with a brief cause and citations.",
            json.dumps(sample["sources"]),
            name,
            monotonic() + 120,
        )
    )
    if not result.parsed or result.done.finish != "stop":
        raise SystemExit("Incomplete local generation")
    print(
        json.dumps(
            {
                "runtime": inventory.version,
                "model": result.done.model,
                "elapsed_s": result.elapsed,
                "incident": sample["incident_id"],
            }
        )
    )


if __name__ == "__main__":
    main()
