"""Synthetic provider failures using the real queue, database and worker state transitions."""

import sys
from time import monotonic, sleep
from unittest.mock import patch
from uuid import UUID

from apps.worker.investigation import consume
from packages.core.runtime import Settings
from packages.models.base import GenerationError, Kind
from packages.storage.controls import awaken
from packages.storage.scope import local_scope


def verify(run: UUID, failure: Kind, expected: list[str]) -> None:
    config = Settings()
    end = monotonic() + 45
    with patch("apps.worker.investigation.execute_plan", side_effect=GenerationError(failure)):
        for stage in expected:
            while monotonic() < end:
                awaken(config)
                with local_scope(config) as conn:
                    row = conn.execute(
                        "SELECT version,state FROM runs WHERE id=%s", (run,)
                    ).fetchone()
                assert row
                if row["state"] == "queued":
                    break
                sleep(0.25)
            else:
                raise RuntimeError("Retry exceeded timeout")
            assert consume(config, run, row["version"])
            with local_scope(config) as conn:
                row = conn.execute(
                    """
                    SELECT r.state,l.expires_at<=clock_timestamp() AS free
                    FROM runs r JOIN worker_leases l ON r.id=l.run_id WHERE r.id=%s
                """,
                    (run,),
                ).fetchone()
                assert row and row["state"] == stage and row["free"], row


if __name__ == "__main__":
    verify(UUID(sys.argv[1]), "timeout", ["expired"])
    verify(UUID(sys.argv[2]), "policy", ["failed"])
    verify(UUID(sys.argv[3]), "capacity", ["retry_wait", "retry_wait", "failed"])
    verify(UUID(sys.argv[4]), "timeout", ["retry_wait", "retry_wait", "failed"])
