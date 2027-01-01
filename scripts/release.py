"""Plan, reconcile and drive the release or its explicitly labelled rehearsal."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import httpx
from check_release import Rehearsal
from preflight import load, preflight
from release_ops import External
from release_state import STEPS, Conflict, Pending, Scope, drive
from tracking import atomic, git, utc

HOME = Path(".agentforge/release")


def run() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["plan", "status", "run", "resume", "phase"])
    parser.add_argument("--phase", choices=sorted({s[0] for s in STEPS}))
    parser.add_argument("--mode", choices=["release", "rehearsal"], default="release")
    parser.add_argument("--version", required=True, choices=["1.0.0"])
    parser.add_argument("--interrupt", choices=[s[1] for s in STEPS])
    parser.add_argument("--integrated-lab", action="store_true")
    a = parser.parse_args()
    if a.integrated_lab:
        if (a.mode, a.action) != ("rehearsal", "run") or a.phase or a.interrupt:
            parser.error("Integrated lab requires rehearsal run and controls its own interruptions")
        from check_rehearsal import rehearse

        try:
            rehearse()
        except Exception as exc:
            import traceback

            print(
                json.dumps(
                    {
                        "mode": "rehearsal",
                        "trace": [
                            f"{entry.name}:{entry.lineno}"
                            for entry in traceback.extract_tb(exc.__traceback__)
                        ],
                    }
                )
            )
            raise
        return 0
    if (a.action == "phase") != bool(a.phase) or (a.interrupt and a.mode != "rehearsal"):
        parser.error("Use --phase with phase and --interrupt only in rehearsal")
    sha = git("rev-parse", "HEAD")
    real = a.mode == "release"
    cfg = load() if real else None
    scope = Scope(HOME, sha, a.mode, cfg.fingerprint() if cfg else "0" * 64)
    if a.action == "status":
        print(json.dumps(scope.read(), indent=2))
        return 0
    plan = {
        "mode": a.mode,
        "revision": sha,
        "version": a.version,
        "effects": STEPS,
        "targets": [preflight("staging"), preflight("production")] if real else [],
        "permissions": cfg.permissions if cfg else {},
    }
    if a.action == "plan":
        print(json.dumps(plan, indent=2))
        return 0
    scope.path.parent.mkdir(parents=True, exist_ok=True)
    atomic(scope.path.with_name("plan.json"), plan)
    if not real and a.action == "run" and scope.path.exists():
        raise Conflict("Use resume")
    adapter = External(cfg) if cfg else Rehearsal(scope.path.parent, scope)
    try:
        state = drive(
            scope,
            adapter.probe,
            adapter.apply,
            resume=a.action != "run",
            phase=a.phase,
            interrupt=a.interrupt or "",
        )
    except Pending as exc:
        state = scope.read()
        observed = state.get("pending") in ("stability", "observation") and str(exc) == "monitoring"
        status = "BLOQUEADO_EXTERNO"
        if observed:
            status = "LANCADO_EM_OBSERVACAO" if "release" in state["done"] else "STABILIZING"
        elif state.get("pending") in ("tag", "release") and "stability" in state["done"]:
            status = "PRD_ATIVA_RELEASE_PENDENTE"
        outcome = {
            **scope.identity(),
            "status": status,
            "pending": state.get("pending"),
            "reason": str(exc),
            "at": utc(),
            "completed": list(state["done"]),
        }
        atomic(scope.path.with_name("outcome.json"), outcome)
        print(json.dumps(outcome))
        return 3 if observed else 2
    print(json.dumps(state, indent=2))
    return 0


if __name__ == "__main__":
    try:
        result = run()
    except InterruptedError:
        print(json.dumps({"mode": "rehearsal", "status": "INTERRUPTED"}))
        result = 1
    except (
        Conflict,
        TypeError,
        ValueError,
        KeyError,
        RuntimeError,
        OSError,
        httpx.HTTPError,
        subprocess.SubprocessError,
    ) as e:
        print(json.dumps({"status": "RECONCILE", "type": type(e).__name__}))
        result = 1
    sys.exit(result)
