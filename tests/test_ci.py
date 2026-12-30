from pathlib import Path

import pytest
from check_ci import FILE, JOBS, trusted, validate


def test_lab_and_deployment_use_same_patched_base() -> None:
    def runtime(path: str) -> list[str]:
        lines = Path(path).read_text(encoding="utf8").splitlines()
        return lines[: lines.index("FROM runtime-base AS builder")]

    lab = runtime("ops/lab.Dockerfile")
    assert lab == runtime("deploy/images/runtime.Dockerfile")
    assert any("sqlite-libs=" in line and "apk add" in line for line in lab)


def test_promotion_needs_exact_ref_protection_and_success() -> None:
    results = dict.fromkeys(JOBS, "success")
    ref = "refs/heads/main"
    assert trusted("push", ref, True, results)
    assert not trusted("pull_request", ref, True, results)
    assert not trusted("push", "refs/heads/fork", True, results)
    assert not trusted("push", ref, False, results)
    for job in JOBS:
        for status in ("skipped", "cancelled", "failure", "pending"):
            assert not trusted("push", ref, True, {**results, job: status})


def test_workflow_guards() -> None:
    body = FILE.read_text(encoding="utf8")
    validate(body)
    for old, new in (
        ("pull_request:", "pull_request_target:"),
        ("contents: read", "contents: write"),
        ("fetch-depth: 0", "fetch-depth: 1"),
        ("actions/checkout@", "actions/checkout@moving"),
        ("persist-credentials: false", "persist-credentials: true"),
        ("github.ref_protected", "true"),
        ("--cov-fail-under=85", "--cov-fail-under=1"),
        ("make supply-chain", "echo missing"),
    ):
        with pytest.raises(ValueError):
            validate(body.replace(old, new, 1))
