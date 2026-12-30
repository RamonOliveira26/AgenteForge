"""Two throwaway namespaces. The second hosts blue and isolated green."""

import os
from pathlib import Path
from typing import Any

from kube_lab import Lab, database
from promotion import ROUTE, active, approved, cutover, exclusive
from rollout_lab import apply_candidate, inspect_pods, workspace
from tracking import atomic


def route(lab: Lab, ns: str, selector: str) -> None:
    lab.apply(
        {
            "apiVersion": "networking.k8s.io/v1",
            "kind": "Ingress",
            "metadata": {"name": ROUTE},
            "spec": {
                "ingressClassName": "traefik",
                "rules": [
                    {
                        "host": "forge.invalid",
                        "http": {
                            "paths": [
                                {
                                    "path": p,
                                    "pathType": "Prefix",
                                    "backend": {
                                        "service": {
                                            "name": selector + "-" + kind,
                                            "port": {"name": "http"},
                                        }
                                    },
                                }
                                for p, kind in (("/api", "api"), ("/", "web"))
                            ]
                        },
                    }
                ],
            },
        },
        ns=ns,
    )


def exercise(lab: Lab, m: dict[str, Any], chart: Path, ns: str) -> None:
    def k(*args: str) -> str:
        return lab.kubectl(*args, ns=ns)

    blue, green = "forge-blue", "forge-green"
    database(lab, ns)
    apply_candidate(lab, m, chart, ns, release=blue)
    route(lab, ns, blue)
    with exclusive(k):
        try:
            with exclusive(k):
                raise AssertionError("Concurrent promotion")
        except PermissionError:
            pass
        old = active(k, "forge.invalid")
        apply_candidate(lab, m, chart, ns, release=green, workers=0)
        assert inspect_pods(lab, ns, m, green) == {"web", "api", "migrate"}
        try:
            cutover(k, "forge.invalid", (blue, "stale"), green, 1, 1)
        except PermissionError:
            pass
        else:
            raise AssertionError("Stale traffic switch")
        assert active(k, "forge.invalid") == old
        cutover(k, "forge.invalid", old, green, 1, 1)
        assert active(k, "forge.invalid")[0] == green
        assert inspect_pods(lab, ns, m, green) == {"api", "worker", "web", "migrate"}
        assert "worker" not in inspect_pods(lab, ns, m, blue)


if __name__ == "__main__":
    os.environ.pop("AF_PRODUCTION_APPROVAL", None)
    with workspace() as (lab, m, chart):
        try:
            approved(m)
        except PermissionError:
            pass
        else:
            raise AssertionError("Missing environment approval")
        database(lab, "validation")
        apply_candidate(lab, m, chart, "validation")
        lab.kubectl("delete", "namespace", "validation", "--wait=true", "--timeout=180s")
        exercise(lab, m, chart, "promotion")
    atomic(
        Path(".agentforge/evidence/088/switch.json"),
        {
            "profile": "lab",
            "candidate": m["revision"],
            "namespaces": 2,
            "approval_denied": True,
            "stale_denied": True,
            "exclusive": True,
        },
    )
    print("Signed image reuse, two namespaces, lock, pre-switch failure and worker handoff passed")
