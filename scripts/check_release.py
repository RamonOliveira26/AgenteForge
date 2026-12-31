"""Contract fixtures isolated from any operator environment, plus a real local Git tag."""

import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from oci import digest, encode
from release_state import STEPS, WINDOWS, Conflict, Data, Scope, drive, due
from tracking import atomic, git


class Rehearsal:
    def __init__(self, base: Path, scope: Scope):
        if scope.mode != "rehearsal" or base.resolve() == Path.cwd():
            raise PermissionError("Disposable target required")
        self.base = base
        self.scope = scope
        self.repo = base / "local.git"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GH_", "GIT_", "AF_"))}
        self.env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_COMMITTER_NAME="Local rehearsal",
            GIT_COMMITTER_EMAIL="lab@example.invalid",
        )
        if not self.repo.exists():
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--bare",
                    "--no-local",
                    "--quiet",
                    git("rev-parse", "--show-toplevel"),
                    str(self.repo),
                ],
                env=self.env,
                check=True,
                timeout=80,
            )
            self.run("remote", "remove", "origin")
        assert not self.run("remote")

    def run(self, *args: str) -> str:
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=" + os.devnull, "--git-dir", str(self.repo), *args],
            env=self.env,
            text=True,
            timeout=30,
        ).strip()

    def probe(self, name: str, identity: Data) -> Data | None:
        if name == "tag":
            if not self.run("tag", "--list", "v1.0.0"):
                return None
            if self.run("cat-file", "-t", "v1.0.0") != "tag":
                raise Conflict("Expected annotated tag")
            return {**identity, "revision": self.run("rev-parse", "v1.0.0^{}")}
        path = self.base / (name + ".json")
        if not path.is_file():
            return None
        data: Data = json.loads(path.read_bytes())
        return data

    def apply(self, name: str, identity: Data) -> None:
        if name == "tag":
            self.run("tag", "-a", "v1.0.0", identity["revision"], "-m", "AgentForge rehearsal")
            return
        result = {**identity, "simulated": True}
        if name == "artifacts":
            result["manifest"] = digest(encode(identity))
        path = self.base / (name + ".json")
        with path.open("x", encoding="utf8") as stream:
            json.dump(result, stream)


def schedule() -> None:
    start = datetime.now(UTC)
    proofs: Data = {}
    for second in WINDOWS:
        instant = start + timedelta(seconds=second / 60)
        assert due(start, instant - timedelta(seconds=1), proofs, lab=True, accelerate=60) is None
        assert due(start, instant, proofs, lab=True, accelerate=60) == second
        proofs[str(second)] = instant.isoformat()
    try:
        due(start, start + timedelta(minutes=12), {})
    except Conflict:
        pass
    else:
        raise AssertionError("Missing check accepted")


def exercise(base: Path) -> None:
    scope = Scope(base / "journal", git("rev-parse", "HEAD"), "rehearsal", "0" * 64)
    for idx, (_, step) in enumerate(STEPS):
        adapter = Rehearsal(base, scope)
        try:
            drive(scope, adapter.probe, adapter.apply, resume=idx > 0, interrupt=step)
        except InterruptedError as exc:
            assert str(exc) == step
        else:
            raise AssertionError(step)
        assert scope.read()["pending"] == step
    adapter = Rehearsal(base, scope)
    data = drive(scope, adapter.probe, adapter.apply, resume=True)
    assert data["status"] == "REHEARSAL_PASSED" and len(data["done"]) == len(STEPS)
    assert not (scope.home / "release").exists()
    assert adapter.run("tag", "--list") == "v1.0.0"
    assert len(list(base.glob("*.json"))) == len(STEPS) - 1
    schedule()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
    atomic(
        Path(".agentforge/evidence/090/rehearsal.json"),
        {
            "mode": "rehearsal",
            "effects": len(STEPS),
            "repository": "disposable",
            "clock": "accelerated",
            "production": False,
        },
    )
    print(
        "Rehearsal interruptions, Git tag, lost monitor, accelerated windows and exact recovery passed"
    )
