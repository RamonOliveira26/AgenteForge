"""The lab never reads production bindings or uses the external deployment client."""

from pathlib import Path

from kube_lab import database
from rollout_lab import apply_candidate, workspace
from tracking import atomic

if __name__ == "__main__":
    cases = {}
    with workspace() as (lab, manifest, chart):
        for ns, fault in (("stage", ""), ("bad-migration", "migration"), ("bad-probe", "probe")):
            print("Starting isolated scenario", ns, flush=True)
            database(lab, ns)
            cases[ns] = apply_candidate(lab, manifest, chart, ns, fault=fault)
            assert cases[ns]["status"] == ("STOPPED" if fault else "READY")
            assert cases[ns]["traffic"] is False
            assert not lab.kubectl("get", "ingress", "-o", "name", ns=ns)
            kinds = lab.kubectl("get", "services", "-o", "jsonpath={.items[*].spec.type}", ns=ns)
            assert set(kinds.split()) == {"ClusterIP"}
            print(ns, cases[ns]["status"], flush=True)
            lab.kubectl("delete", "namespace", ns, "--wait=true", "--timeout=180s")
    atomic(Path(".agentforge/evidence/087/staging.json"), {"profile": "lab", "cases": cases})
    print(
        "Local staging install, digest identity, failed migration and failed probe containment passed"
    )
