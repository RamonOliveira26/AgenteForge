"""Reproducible quality gates. Run from the root via GNU Make or Python."""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep
from urllib.request import Request, urlopen
from uuid import uuid4

from lab import setup
from tracking import atomic

WEB = Path("apps/web")
SUITES = {1: ["scripts/check_lab.py", "scripts/check_storage.py", "scripts/check_demo.py"]}


def run(*args: str, cwd: Path = Path(".")) -> None:
    print(">", *args, flush=True)
    executable = shutil.which(args[0])
    if not executable:
        raise SystemExit(f"Missing tool {args[0]}")
    subprocess.run([executable, *args[1:]], cwd=cwd, check=True)


def smoke() -> None:
    port = int(os.environ.get("LAB_API_PORT", "8100"))
    base = f"http://127.0.0.1:{port}"
    with urlopen(base + "/api/v1/lab", timeout=10) as response:
        lab = json.load(response)
    body = {"incident_id": "INC-001", "strategy": "single",
            "workflow_version_id": lab["workflow_version_id"]}
    request = Request(base + "/api/v1/runs", data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json", "Idempotency-Key": str(uuid4())})
    with urlopen(request, timeout=10) as response:
        if response.status != 202:
            raise RuntimeError("Admission failed")
        run_id = json.load(response)["id"]
    location = base + "/api/v1/runs/" + run_id
    deadline = monotonic() + 90
    while monotonic() < deadline:
        with urlopen(location, timeout=10) as response:
            state = json.load(response)["state"]
        if state == "succeeded":
            break
        sleep(1)
    else:
        raise RuntimeError("Worker did not finish")
    with urlopen(location + "/report", timeout=10) as response:
        report = json.load(response)
    if report["finding"] != "schema_mismatch" or report["mode"] != "simulation":
        raise RuntimeError("Unexpected report")
    print("Local simulation passed", run_id)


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
    for command in (["ruff", "check", "apps", "packages", "scripts", "tests"], ["mypy"],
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
        case ["setup"]:
            setup()
            run("uv", "sync", "--locked", "--no-install-workspace")
            run("pnpm", "install", "--frozen-lockfile", "--ignore-scripts", cwd=WEB)
        case ["smoke"]:
            smoke()
        case ["check", step] if re.fullmatch(r"00[1-9]|0[1-9][0-9]|100", step):
            check()
        case ["verify", phase]:
            suites = suites_for(int(phase))
            started = datetime.now(UTC).isoformat()
            check()
            for path in suites:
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
