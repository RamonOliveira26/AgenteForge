"""Private worktree ledger. Operates offline and never runs repository configuration."""
import argparse
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

HOME = Path(".agentforge")
EVIDENCE = HOME / "evidence"
STEPS = {f"{n:03d}" for n in range(1, 101)}
Data = dict[str, Any]


def utc() -> str:
    return datetime.now(UTC).isoformat()


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True, stderr=subprocess.PIPE).strip()


def read(path: Path) -> Data:
    result = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(result, dict):
        raise TypeError("invalid ledger")
    return result


def atomic(path: Path, data: Data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    temp = Path(f.name)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def lock() -> Iterator[None]:
    HOME.mkdir(exist_ok=True)
    with (HOME / "lock").open("a+b") as handle:
        handle.seek(0)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def history(base: str) -> dict[str, list[str]]:
    if base != "EMPTY":
        if not re.fullmatch("[a-f0-9]{40,64}", base):
            raise ValueError("invalid base")
        git("merge-base", "--is-ancestor", base, "HEAD")
    else:
        try:
            git("rev-parse", "--verify", "HEAD")
        except subprocess.CalledProcessError:
            return {}
    rev = "HEAD" if base == "EMPTY" else f"{base}..HEAD"
    result: dict[str, list[str]] = defaultdict(list)
    log = git("log", "--reverse", "--format=%H%x00%(trailers:only,unfold)%x1e", rev)
    for commit in log.split("\x1e"):
        if not commit.strip():
            continue
        sha, trailers = commit.strip().split("\0", 1)
        for step in re.findall(r"(?m)^AgentForge-Step: (\d{3})$", trailers):
            if step not in STEPS:
                raise ValueError("invalid step")
            result[step].append(sha)
    return result


def receipt(step: str, sha: str, version: str) -> Data:
    directory = EVIDENCE / step
    check = directory / "check.json"
    push = directory / "push.json"
    tests = directory / "tests.log"
    meta = read(check) if check.exists() else {}
    sent = read(push) if push.exists() else {}
    if sent and sent.get("commit") != sha:
        raise ValueError("commit mismatch")
    ok = tests.exists() and meta.get("passed") is True
    return {
        "step": step, "commit": sha, "version": version,
        "commands": meta.get("commands", []), "checks": meta,
        "environment": platform.system() + " " + platform.python_version(),
        "started_at": meta.get("started_at"), "ended_at": sent.get("ended_at", utc()),
        "tree": git("rev-parse", sha + "^{tree}"),
        "evidence_refs": [p.as_posix() for p in (tests, check, push) if p.exists()],
        "pending": ([] if ok else ["checks"]) + ([] if sent.get("push") else ["push"])
        + meta.get("pending", []),
    }


def reconcile(write: bool = False, step: str | None = None) -> Data:
    config = read(HOME / "base.json") if (HOME / "base.json").exists() else {}
    base = config.get("base_sha", "EMPTY")
    commits = history(base)
    duplicates = sorted(n for n, shas in commits.items() if len(shas) > 1)
    if step and (step not in commits or step in duplicates):
        raise ValueError("no unique commit")
    saved = {p.parent.name: read(p) for p in EVIDENCE.glob("*/receipt.json")}
    conflicts = [n for n, r in saved.items() if commits.get(n) != [r.get("commit")]]
    for n, shas in commits.items():
        if n in conflicts or n in duplicates:
            continue
        if write and (step == n or (not step and n not in saved)):
            saved[n] = receipt(n, shas[0], config.get("version", "1.0.0"))
            atomic(EVIDENCE / n / "receipt.json", saved[n])
    missing = sorted(STEPS.difference(commits))
    unrecorded = sorted(commits.keys() - saved.keys())
    pending = {n: r["pending"] for n, r in saved.items() if r["pending"]}
    done = sorted(set(saved) - set(conflicts) - set(duplicates) - set(pending))
    state = {
        "project": "AgentForge", "version": config.get("version", "1.0.0"),
        "status": "EM_IMPLEMENTACAO" if len(done) < 100 else "IMPLEMENTADO_LOCALMENTE",
        "updated_at_utc": utc(), "implementation": {
            "base_sha": base, "branch": git("branch", "--show-current"),
            "expected_steps": 100, "verified_steps": done, "missing_steps": missing,
            "duplicate_steps": duplicates, "conflicts": conflicts, "unrecorded": unrecorded,
            "implementation_head": git("rev-parse", "HEAD") if commits else None,
        }, "pending": pending,
    }
    if write:
        atomic(HOME / "state.json", state)
    return state


def available(*command: str) -> bool:
    executable = shutil.which(command[0])
    if not executable:
        return False
    try:
        return subprocess.run([executable, *command[1:]], check=False, timeout=12, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def doctor() -> Data:
    current = {name: available(name, "--version") for name in ("git", "node", "pnpm", "uv")}
    current["python"] = sys.version_info >= (3, 12)
    current["compose"] = available("docker", "compose", "version")
    current["engine"] = available("docker", "info")
    ports = {}
    for port in (5173, 8100, 55432, 56379):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
                ports[port] = "free"
            except OSError:
                ports[port] = "busy"
    return {"current": current, "free_mb": shutil.disk_usage(".").free // 2**20,
            "ports": ports, "future": {k: bool(shutil.which(k)) for k in
                                      ("kubectl", "helm", "kind", "ollama")}}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["doctor", "status", "record", "reconcile"])
    parser.add_argument("step", nargs="?")
    args = parser.parse_args()
    if args.action == "doctor":
        print(json.dumps(doctor(), indent=2))
        return
    if (args.action == "record") != bool(args.step):
        parser.error("only record requires a step")
    try:
        with lock():
            result = reconcile(args.action != "status", args.step)
        impl = result["implementation"]
        print(json.dumps({**impl, "missing_steps": len(impl["missing_steps"]),
                          "pending": result["pending"]}))
        if impl["conflicts"] or impl["duplicate_steps"]:
            sys.exit(1)
    except (ValueError, TypeError, OSError, subprocess.CalledProcessError):
        sys.exit("Cannot read or update ledger. Check lock, history and private receipts.")
