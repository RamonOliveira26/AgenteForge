"""Read exact check results and reconcile the tag and release without moving refs."""

import hashlib
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
from check_ci import JOBS
from preflight import REPO, Configuration
from release_state import Conflict, Data, Pending
from tracking import git, history

BASE = "https://api.github.com/repos/" + REPO
WEB = "https://github.com/" + REPO
TAG = "v1.0.0"


def github(route: str, *, optional: bool = False, anonymous: bool = False) -> Any:
    headers = {"Accept": "application/vnd.github+json"}
    if not anonymous and os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    response = httpx.get(
        BASE + route, headers=headers, timeout=20, follow_redirects=False, trust_env=False
    )
    if response.status_code == 404 and optional:
        return None
    response.raise_for_status()
    return response.json()


def checks(sha: str) -> Data:
    if (
        git("remote", "get-url", "--push", "origin") != WEB + ".git"
        or git("remote", "get-url", "origin") != WEB + ".git"
    ):
        raise Conflict("Unexpected origin")
    if git("status", "--porcelain") or git("rev-parse", "HEAD") != sha:
        raise Conflict("Checkout changed")
    series = history("EMPTY")
    if sorted(series) != [f"{i:03d}" for i in range(1, 101)] or any(
        len(v) != 1 for v in series.values()
    ):
        raise Pending("implementation_history")
    repo = github("")
    branch = github("/branches/main")
    if (
        repo["full_name"] != REPO
        or repo["default_branch"] != "main"
        or branch["commit"]["sha"] != sha
    ):
        raise Conflict("Repository or branch changed")
    if not branch["protected"]:
        raise Pending("branch_protection")
    suite = github("/actions/workflows/check.yml/runs?event=push&head_sha=" + sha)
    runs = [
        r for r in suite["workflow_runs"] if r["head_branch"] == "main" and r["head_sha"] == sha
    ]
    if not runs or runs[0]["conclusion"] != "success":
        raise Pending("integrated_checks")
    rows = github("/actions/runs/" + str(int(runs[0]["id"])) + "/jobs?filter=latest")["jobs"]
    for name in JOBS | {"trusted-revision"}:
        if [r["conclusion"] for r in rows if r["name"] == name] != ["success"]:
            raise Pending(name)
    return {
        "ci": runs[0]["html_url"],
        "visibility": repo["visibility"],
        "tree": git("rev-parse", "HEAD^{tree}"),
    }


def tag(sha: str) -> str | None:
    refs = git("ls-remote", "origin", "refs/tags/" + TAG, "refs/tags/" + TAG + "^{}")
    if not refs:
        return None
    mapped = {r.split()[1]: r.split()[0] for r in refs.splitlines()}
    if mapped.get("refs/tags/" + TAG + "^{}") != sha:
        raise Conflict("Tag mismatch")
    return mapped["refs/tags/" + TAG]


def allow(cfg: Configuration, identity: Data) -> None:
    proof = checks(identity["revision"])
    if (
        not cfg.permissions.get("publish_release")
        or not cfg.license
        or os.getenv("AF_APPROVED_VISIBILITY") != proof["visibility"]
        or os.getenv("AF_APPROVED_PUBLICATION") != identity["manifest"]
        or cfg.fingerprint() != os.getenv("AF_APPROVED_CONFIG_SHA256")
    ):
        raise Pending("publication_approval")


def push_tag(sha: str) -> None:
    if tag(sha):
        return
    if git("tag", "--list", TAG):
        if git("cat-file", "-t", TAG) != "tag" or git("rev-parse", TAG + "^{}") != sha:
            raise Conflict("Different local tag")
    else:
        git(
            "tag",
            "-s" if os.getenv("AF_REQUIRE_SIGNED_TAG") == "1" else "-a",
            TAG,
            sha,
            "-m",
            "AgentForge " + TAG,
        )
    if os.getenv("AF_REQUIRE_SIGNED_TAG") == "1":
        git("verify-tag", TAG)
    git("push", "origin", "refs/tags/" + TAG)


def gh(*args: str) -> None:
    subprocess.run(
        ["gh", "release", *args, "--repo", WEB],
        check=True,
        timeout=180,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def materials(folder: Path, m: Data) -> dict[str, str]:
    approved = {
        "release-manifest.json",
        "agentforge.tgz",
        "provenance.json",
        *(role + ".cdx.json" for role in ("api", "worker", "web", "migrate")),
    }
    hashes = {}
    for name in sorted(approved):
        path = folder / name
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if path.is_symlink() or name != "release-manifest.json" and m["checksums"][name] != actual:
            raise Conflict("Release asset changed")
        hashes[name] = actual
    totals = "".join(value + "  " + key + "\n" for key, value in hashes.items()).encode()
    (folder / "SHA256SUMS").write_bytes(totals)
    hashes["SHA256SUMS"] = hashlib.sha256(totals).hexdigest()
    return hashes


def release(sha: str, folder: Path, manifest: Data, *, write: bool) -> str | None:
    if not tag(sha):
        raise Pending("tag")
    sums = materials(folder, manifest)
    target = WEB + "/releases/tag/" + TAG
    notes = Path("release/notes.md").read_text(encoding="utf8")
    notes += "\n\n" + "\n".join(
        "- " + v["repository"] + "@" + v["digest"]
        for k, v in manifest["assets"].items()
        if k in ("api", "web", "migrate", "worker")
    )

    def fetch() -> Data | None:
        results = github("/releases?per_page=100")
        matches = [v for v in results if v["tag_name"] == TAG]
        if len(matches) > 1 or (not matches and len(results) >= 100):
            raise Conflict("Ambiguous release")
        return matches[0] if matches else None

    data = fetch()
    if not data:
        if not write:
            return None
        gh(
            "create",
            TAG,
            "--draft",
            "--verify-tag",
            "--title",
            "AgentForge 1.0.0",
            "--notes",
            notes,
        )
        data = fetch()
        if not data:
            raise Pending("draft_not_visible")
    if data["body"].replace("\r\n", "\n").strip() != notes.strip() or data["prerelease"]:
        raise Conflict("Unexpected release body")
    assets = {a["name"]: a for a in data["assets"]}
    if set(assets) - set(sums) or len(assets) != len(data["assets"]):
        raise Conflict("Unexpected assets")
    for name, value in sums.items():
        if name in assets and assets[name].get("digest") != "sha256:" + value:
            raise Conflict("Release asset conflict")
    if data["draft"]:
        if not write:
            return None
        if set(sums) - set(assets):
            gh("upload", TAG, *(str(folder / n) for n in sorted(set(sums) - set(assets))))
        fresh = fetch()
        if not fresh or {a["name"]: a["digest"] for a in fresh["assets"]} != {
            n: "sha256:" + v for n, v in sums.items()
        }:
            raise Conflict("Missing assets")
        gh("edit", TAG, "--draft=false", "--latest=false")
        return None
    if data["html_url"] != target or set(assets) != set(sums):
        raise Conflict("Incomplete published release")
    with TemporaryDirectory() as tmp:
        gh("download", TAG, "--dir", tmp)
        for name, value in sums.items():
            if hashlib.sha256((Path(tmp) / name).read_bytes()).hexdigest() != value:
                raise Conflict("Asset download failed")
    if github("")["visibility"] == "public":
        with httpx.Client(timeout=60, trust_env=False, follow_redirects=True) as client:
            client.get(target).raise_for_status()
            for name, value in sums.items():
                response = client.get(WEB + "/releases/download/" + TAG + "/" + name)
                response.raise_for_status()
                if hashlib.sha256(response.content).hexdigest() != value:
                    raise Conflict("Anonymous asset mismatch")
    return target
