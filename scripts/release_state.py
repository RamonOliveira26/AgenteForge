"""Write-ahead journal. Read back the destination even if the last receipt says done."""

import json
import re
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from oci import digest, encode
from preflight import REPO
from tracking import atomic, utc

STEPS = (
    ("R1", "integrate"),
    ("R2", "artifacts"),
    ("R6", "arm"),
    ("R3", "staging"),
    ("R4", "approval"),
    ("R5", "production"),
    ("R6", "stability"),
    ("R7", "tag"),
    ("R7", "release"),
    ("R8", "observation"),
)
Data = dict[str, Any]
WINDOWS = (300, 1800, 7200, 86400)


class Pending(Exception):
    pass


class Conflict(Exception):
    pass


@contextmanager
def mutex(home: Path) -> Iterator[None]:
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (home / "operation.lock").open("a+b") as f:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


@dataclass(frozen=True)
class Scope:
    home: Path
    revision: str
    mode: str
    environment: str

    @property
    def path(self) -> Path:
        if (
            not re.fullmatch("[a-f0-9]{40}", self.revision)
            or self.mode not in {"rehearsal", "release"}
            or not re.fullmatch("[a-f0-9]{64}", self.environment)
        ):
            raise ValueError("Invalid release scope")
        return self.home / self.mode / "1.0.0" / self.revision / "state.json"

    def identity(self) -> Data:
        return {
            "revision": self.revision,
            "repository": REPO,
            "version": "1.0.0",
            "mode": self.mode,
            "configuration": self.environment,
        }

    def read(self) -> Data:
        if not self.path.exists():
            return {
                **self.identity(),
                "done": {},
                "status": "NEW",
                "pending": None,
                "manifest": None,
            }
        data: Data = json.loads(self.path.read_bytes())
        if any(data[k] != v for k, v in self.identity().items()):
            raise Conflict("Scope changed")
        return data


def drive(
    scope: Scope,
    probe: Callable[[str, Data], Data | None],
    apply: Callable[[str, Data], None],
    *,
    resume: bool,
    phase: str | None = None,
    interrupt: str = "",
) -> Data:
    with mutex(scope.home / scope.mode):
        data = scope.read()
        if data["status"] != "NEW" and not resume:
            raise Conflict("Use resume")
        for number, effect in STEPS:
            identity = {
                **scope.identity(),
                "phase": number,
                "effect": effect,
                "manifest": None if effect in ("integrate", "artifacts") else data["manifest"],
            }
            key = digest(encode(identity))
            done = data["done"].get(effect)
            if phase and number != phase and not done:
                if any(s[0] == phase and s[1] in data["done"] for s in STEPS):
                    return data
                raise Pending("prior_phase")
            if done and done["key"] != key:
                raise Conflict("Operation key changed")
            if not done:
                data.update(pending=effect, phase=number, status="RUNNING", updated=utc())
                atomic(scope.path, data)
            observed = probe(effect, identity)
            if observed is None:
                if done:
                    raise Conflict("Remote state no longer matches")
                apply(effect, identity)
                if scope.mode == "rehearsal" and interrupt == effect:
                    raise InterruptedError(effect)
                observed = probe(effect, identity)
                if observed is None:
                    raise Pending(effect)
            if observed["revision"] != scope.revision or observed["mode"] != scope.mode:
                raise Conflict("Revision or mode mismatch")
            if effect == "artifacts":
                if not re.fullmatch("sha256:[a-f0-9]{64}", observed["manifest"]):
                    raise Conflict("Invalid digest")
                data["manifest"] = observed["manifest"]
            if effect != "integrate" and observed["manifest"] != data["manifest"]:
                raise Conflict("Manifest mismatch")
            if done and observed != done["receipt"]:
                raise Conflict("External identity changed")
            if not done:
                data["done"][effect] = {"key": key, "receipt": observed, "at": utc()}
                data.update(pending=None, status="CHECKPOINT", updated=utc())
                atomic(scope.path, data)
        data.update(
            status="REHEARSAL_PASSED" if scope.mode == "rehearsal" else "LANCADO_VERIFICADO",
            updated=utc(),
        )
        atomic(scope.path, data)
        return data


def due(
    began: datetime, now: datetime, proofs: Data, *, accelerate: int = 1, lab: bool = False
) -> int | None:
    if began.utcoffset() != timedelta(0) or now.utcoffset() != timedelta(0) or now < began:
        raise ValueError("UTC required")
    if accelerate < 1 or (not lab and accelerate != 1):
        raise ValueError("Cannot accelerate production")
    elapsed = (now - began).total_seconds() * accelerate
    for seconds in WINDOWS:
        if str(seconds) in proofs:
            continue
        if elapsed < seconds:
            return None
        if elapsed > seconds + 180:
            raise Conflict("Missing observation")
        return seconds
    return None


def incident(rows: list[Data]) -> bool:
    if not rows:
        raise Pending("No observations")
    streak = 0
    slow_since: datetime | None = None
    for row in rows:
        if any(
            row.get(k) is not True
            for k in (
                "isolation",
                "approval",
                "integrity",
                "cost",
                "telemetry",
                "effects",
                "version",
                "alerts",
            )
        ):
            return True
        streak = 0 if row["available"] else streak + 1
        if streak >= 3 or row["eligible_stalled_s"] > 120:
            return True
        if row["period_s"] == 300 and row["n"] >= 100:
            if row["server_errors"] / row["n"] > 0.01:
                return True
            if row["read_ms"] > 500 or row["admit_ms"] > 800:
                stamp = datetime.fromisoformat(row["at"])
                if slow_since is not None and stamp - slow_since >= timedelta(minutes=5):
                    return True
                slow_since = slow_since or stamp
            else:
                slow_since = None
        else:
            slow_since = None
    return False
