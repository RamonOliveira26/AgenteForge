"""Reproducible quality gates. Run from the root via GNU Make or Python."""
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep
from urllib.request import urlopen

from lab import setup
from tracking import atomic

WEB = Path("apps/web")
SUITES = {1: ["scripts/check_lab.py", "scripts/check_storage.py", "scripts/check_demo.py"],
          2:["scripts/check_tenancy.py", "scripts/check_members.py"],
          3:["scripts/check_baseline.py"],4:["scripts/check_runtime.py"],5:["scripts/check_approval.py"],6:["scripts/check_firefox.py"],
          7:["scripts/check_trace.py","scripts/check_metrics.py","scripts/check_dashboards.py",
             "scripts/check_fixtures.py","scripts/check_scores.py","scripts/check_benchmark.py",
             "scripts/check_monitor.py","scripts/check_agentops.py"],
          8:["scripts/check_risk.py","scripts/check_retention.py","scripts/check_migrations.py",
             "scripts/check_recovery.py","scripts/check_chaos.py","scripts/check_rotation.py",
             "scripts/check_gate.py"],
          9:["scripts/check_images.py","scripts/check_chart.py","scripts/check_edge.py","scripts/check_targets.py",
             "scripts/check_ci.py","scripts/check_artifacts.py","scripts/check_staging.py","scripts/check_promotion.py",
             "scripts/check_rollback.py","scripts/check_release.py"],
          10:["scripts/check_freeze.py"]}


def run(*args: str, cwd: Path = Path(".")) -> None:
    print(">", *args, flush=True)
    executable = shutil.which(args[0])
    if not executable:
        raise SystemExit(f"Missing tool {args[0]}")
    subprocess.run([executable, *args[1:]], cwd=cwd, check=True)


def smoke() -> None:
    port = int(os.environ.get("LAB_API_PORT", "8100"))
    base = f"http://127.0.0.1:{port}"
    realm = Path(".agentforge/identity/forge-realm.json").resolve(strict=True)
    deadline = monotonic() + 480
    while monotonic() < deadline:
        try:
            with urlopen("http://127.0.0.1:18180/realms/forge/.well-known/openid-configuration",
                         timeout=4) as response:
                if response.status==200:
                    break
        except OSError:
            sleep(2)
    else:
        raise RuntimeError("Keycloak on 127.0.0.1:18180 not ready after 480 s. Check make logs privately, then retry make smoke.")
    os.environ.update(REALM_PATH=realm.as_posix(), AF_LAB_API=base)
    run("node","node_modules/@playwright/test/cli.js","test","investigation.spec.ts",cwd=WEB)
    print("Authenticated local simulation passed")


def suites_for(phase: int) -> list[str]:
    if phase < 1 or phase > 10:
        raise ValueError("Invalid phase")
    suites = []
    for number in range(1, phase + 1):
        if not SUITES.get(number):
            raise ValueError(f"Missing suites for phase {number}")
        suites.extend(SUITES[number])
    return suites


def check() -> None:
    run("uv", "lock", "--check")
    for command in (["ruff", "check", "apps", "packages", "scripts", "tests", "evals"], ["mypy"],
                    ["pytest", "-q"], ["python", "-m", "scripts.schema", "--check"]):
        run("uv", "run", "--no-sync", *command)
    types = WEB / "src/schema.d.ts"
    original = types.read_bytes()
    run("pnpm", "generate", cwd=WEB)
    if types.read_bytes() != original:
        raise RuntimeError("Regenerate and review web client")
    for task in ("typecheck", "test", "build"):
        run("pnpm", task, cwd=WEB)


def main() -> None:
    match sys.argv[1:]:
        case ["benchmark", *args]:
            try:
                run("uv","run","--no-sync","python","-m","evals.benchmark",*args)
            except subprocess.CalledProcessError as exc:
                raise SystemExit(exc.returncode) from None
        case ["readiness"]:
            command = ["uv", "run", "--no-sync", "python", "-m", "scripts.readiness"]
            raise SystemExit(subprocess.run(command, check=False).returncode)
        case ["setup"]:
            setup()
            run("uv", "sync", "--locked", "--no-install-workspace")
            run("pnpm", "install", "--frozen-lockfile", "--ignore-scripts", cwd=WEB)
        case ["release-check",*args]:
            run("uv","run","--no-sync","python","scripts/release_check.py",*args)
        case ["demo-real"]:
            try:
                run("uv","run","--no-sync","python","-m","scripts.check_ollama")
            except subprocess.CalledProcessError as exc:
                raise SystemExit(exc.returncode) from None
        case ["demo"]:
            os.environ["AF_BROWSER"]="chromium"
            run("pnpm","exec","playwright","install","chromium","--only-shell",cwd=WEB)
            run(sys.executable,"scripts/lab.py","up")
            smoke()
            print("Run pnpm --dir apps/web dev and visit http://127.0.0.1:5173. Use make down to stop services.")
        case ["smoke"]:
            smoke()
        case ["check", step] if re.fullmatch(r"00[1-9]|0[1-9][0-9]|100", step):
            check()
        case ["verify", phase]:
            suites = suites_for(int(phase))
            started = datetime.now(UTC).isoformat()
            check()
            for path in suites:
                if path=="scripts/check_recovery.py" or path in SUITES[9] or path in SUITES[10]:
                    run("uv","run","--no-sync","python",path)
                else:
                    run(sys.executable, path)
            atomic(Path(f".agentforge/phase-{phase}.json"), {
                "phase": int(phase), "started_at": started,
                "completed_at": datetime.now(UTC).isoformat(), "suites": suites,
                "result": "passed",
            })
        case _:
            raise SystemExit("Use setup, smoke, check NNN or verify N")


if __name__ == "__main__":
    main()
