"""Check the exact non-empty implementation sequence, preserving administrative merges."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any


def audit(repo: Path, through: int, *, candidate: bool = False) -> dict[str, Any]:
    if not 1 <= through <= 100:
        raise ValueError("Step range")

    def git(*args: str) -> str:
        return (
            subprocess.check_output(
                ["git", "-C", str(repo), *args],
                env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                timeout=90,
            )
            .decode()
            .strip()
        )

    if git("rev-parse", "--is-shallow-repository") != "false":
        raise ValueError("Full history required")
    rows = git(
        "log",
        "--reverse",
        "--topo-order",
        "--format=%H%x09%T%x09%P%x09%(trailers:only,unfold,separator=%x1f)",
    ).splitlines()
    commits: list[str] = []
    trees: dict[str, str] = {}
    for line in rows:
        bits = line.split("\t", 3)
        if len(bits) < 3:
            raise ValueError("Missing trailer")
        sha, tree, parents = bits[:3]
        trees[sha] = tree
        labels = [
            t
            for t in (bits[3] if len(bits) > 3 else "").split("\x1f")
            if t.lower().startswith("agentforge-step")
        ]
        if len(parents.split()) > 1 and not labels:
            continue
        if labels != [f"AgentForge-Step: {len(commits) + 1:03d}"] or len(parents.split()) > 1:
            raise ValueError("Missing, malformed, duplicated or reordered step")
        if (parents and trees[parents] == tree) or (
            not parents and not git("ls-tree", "--name-only", sha)
        ):
            raise ValueError("Empty implementation step")
        commits.append(sha)
    if len(commits) != through:
        raise ValueError("Unexpected series length")
    if candidate:
        git("diff", "--check", "HEAD")
        paths = git("status", "--porcelain", "--untracked-files=all")
        if not paths or through == 100:
            raise ValueError("Candidate must include a change before freeze")
    return {
        "through": through,
        "count": len(commits),
        "last_step": commits[-1],
        "tree": git("rev-parse", "HEAD^{tree}"),
        "candidate_diff": candidate,
        "duplicates": [],
        "missing": [],
    }


def parse(value: str) -> int:
    if not re.fullmatch(r"(?:0[0-9]{2}|100)", value) or value == "000":
        raise ValueError("Expected 001 through 100")
    return int(value)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--through", type=parse, required=True)
    args.add_argument("--candidate", action="store_true")
    a = args.parse_args()
    print(json.dumps(audit(Path.cwd(), a.through, candidate=a.candidate)))
    print("Ordered, non-empty implementation history passed")
