"""Guard the unprivileged Actions path and its protected branch boundary."""

import re
from importlib import import_module
from pathlib import Path
from typing import Any

FILE = Path(".github/workflows/check.yml")
JOBS = {"engineering", "integration", "supply"}
TRUST = "github.event_name == 'push' && github.ref == 'refs/heads/main' && github.ref_protected"
PINS = {
    "actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803",
    "actions/setup-node@249970729cb0ef3589644e2896645e5dc5ba9c38",
}


def trusted(event: str, ref: str, protected: bool, statuses: dict[str, str]) -> bool:
    return (
        event == "push"
        and ref == "refs/heads/main"
        and protected
        and set(statuses) == JOBS
        and set(statuses.values()) == {"success"}
    )


def validate(body: str) -> None:
    config: dict[str, Any] = import_module("yaml").safe_load(body)
    if config["on"] != {"pull_request": None, "push": {"branches": ["main"]}} or config[
        "permissions"
    ] != {"contents": "read"}:
        raise ValueError("Unsafe event or token")
    if re.search(
        r"(?i)secrets[.\[]|continue-on-error|pull_request_target|github_token|id-token|self-hosted",
        body,
    ):
        raise ValueError("Untrusted workflow capability")
    jobs = config["jobs"]
    if set(jobs) != JOBS | {"trusted-revision"}:
        raise ValueError("Missing check")
    for name, job in jobs.items():
        if (
            set(job) - {"steps", "runs-on", "timeout-minutes", "if", "needs"}
            or job["runs-on"] != "ubuntu-24.04"
        ):
            raise ValueError("Unexpected runner or privilege")
        if name == "trusted-revision":
            if job["if"] != TRUST or set(job["needs"]) != JOBS:
                raise ValueError("Missing trust boundary")
        elif "if" in job or "needs" in job:
            raise ValueError("Skipped check")
        if not job["steps"][0].get("uses", "").startswith("actions/checkout@"):
            raise ValueError("No checkout")
        for step in job["steps"]:
            if "if" in step or ("uses" in step and step["uses"] not in PINS):
                raise ValueError("Unexpected action")
            if step.get("uses", "").startswith("actions/checkout") and step.get("with") != {
                "persist-credentials": False,
                "fetch-depth": 0,
            }:
                raise ValueError("Credentials or shallow history")
    for key, required in {
        "engineering": ["make check", "--cov-fail-under=85", "check_ci.py"],
        "integration": ["playwright install", "make verify PHASE=10"],
        "supply": ["--download-db-only", "make supply-chain"],
    }.items():
        commands = "\n".join(s.get("run", "") for s in jobs[key]["steps"])
        if any(phrase not in commands for phrase in required):
            raise ValueError("Missing required operation")


if __name__ == "__main__":
    validate(FILE.read_text(encoding="utf8"))
    print("Unprivileged checks, pinned actions, full history and protected push boundary passed")
