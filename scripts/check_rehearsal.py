"""Integrated rehearsal. Never load production settings or route to a remote Git target."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_edge import HOST
from check_release import Rehearsal, schedule
from check_rollback import BLUE, GREEN, exercise
from kube_lab import Lab, database
from oci import digest, encode
from promotion import active
from release_state import Conflict, Data, Scope, drive
from rollout_lab import apply_candidate, inspect_pods, verified_chart, workspace
from tracking import atomic, git


class LocalDelivery(Rehearsal):
    def __init__(self, base: Path, scope: Scope, lab: Lab, m: Data, chart: Path):
        super().__init__(base, scope)
        if m["mode"] != "lab":
            raise Conflict("Rehearsal requires a lab manifest")
        self.lab = lab
        self.m = m
        self.chart = chart
        self.manifest = digest(encode(m))

    def probe(self, name: str, identity: Data) -> Data | None:
        if name not in {"integrate", "artifacts"} and identity["manifest"] != self.manifest:
            raise Conflict("Digest mismatch")
        if name == "artifacts":
            verified_chart(self.chart, self.m)
            return {**identity, "manifest": self.manifest, "build": self.m["revision"]}
        if name == "production":
            # A completed cutover can be recovered even if no local receipt survived.
            if not self.lab.kubectl(
                "get", "namespace", "forge", "--ignore-not-found", "-o", "name"
            ):
                return None
            if active(self.lab.kubectl, HOST)[0] != GREEN:
                raise Conflict("Unexpected active side")
            if inspect_pods(self.lab, "forge", self.m, GREEN) != {
                "api",
                "web",
                "worker",
                "migrate",
            }:
                raise Conflict("Unverified workloads")
            if "worker" in inspect_pods(self.lab, "forge", self.m, BLUE):
                raise Conflict("Old workers still running")
            return {**identity, "side": GREEN, "rollback": BLUE}
        result = super().probe(name, identity)
        if (
            result
            and name == "staging"
            and inspect_pods(self.lab, "validation", self.m) != {"api", "web", "worker", "migrate"}
        ):
            raise Conflict("Staging drift")
        return result

    def apply(self, name: str, identity: Data) -> None:
        print("Rehearsal", name, flush=True)
        if name == "staging":
            database(self.lab, "validation")
            proof = apply_candidate(self.lab, self.m, self.chart, "validation")
            if proof["status"] != "READY" or proof["manifest"] != self.manifest or proof["traffic"]:
                raise Conflict("Unexpected validation result")
            atomic(self.base / "staging.json", {**identity, "namespace": "validation"})
            return
        if name == "production":
            exercise(self.lab, self.m, self.chart, promote_again=True)
            return
        super().apply(name, identity)


def rehearse() -> None:
    def original() -> tuple[str, ...]:
        return (
            git("rev-parse", "HEAD"),
            git("remote", "-v"),
            git("tag", "--list"),
            git("status", "--porcelain"),
        )

    before = original()
    print(
        "Rehearsal only. Disposable Git repository, loopback registry and local cluster.",
        flush=True,
    )
    with TemporaryDirectory() as tmp, workspace(True) as (lab, m, chart):
        base = Path(tmp)
        scope = Scope(base / "journal", before[0], "rehearsal", digest(encode(m))[7:])
        for idx, stop in enumerate(("production", "tag")):
            adapter = LocalDelivery(base, scope, lab, m, chart)
            try:
                drive(scope, adapter.probe, adapter.apply, resume=idx > 0, interrupt=stop)
            except InterruptedError as exc:
                assert str(exc) == stop and scope.read()["pending"] == stop
                print("Rehearsal interrupted after", stop, flush=True)
            else:
                raise AssertionError("Interrupt missing")
        adapter = LocalDelivery(base, scope, lab, m, chart)
        result = drive(scope, adapter.probe, adapter.apply, resume=True)
        assert result["status"] == "REHEARSAL_PASSED" and result["manifest"] == adapter.manifest
        assert not adapter.run("remote") and adapter.run("rev-parse", "v1.0.0^{}") == before[0]
        schedule()
    assert before == original()
    report = {
        "mode": "rehearsal",
        "result": result["status"],
        "source": before[0],
        "candidate": m["revision"],
        "digest": adapter.manifest,
        "interruptions": ["production", "tag"],
        "rollback": BLUE,
        "active": GREEN,
        "simulated": ["approvals", "external release", "observation clock"],
    }
    atomic(Path(".agentforge/evidence/096/lifecycle.json"), report)
    print(json.dumps(report))
