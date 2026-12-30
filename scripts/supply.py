"""Local inventories with explicit missing-data and triage outcomes."""

import argparse
import json
import os
import re
import shutil
import subprocess
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tracking import atomic

VERSION = "0.77.0"
CACHE = Path(".agentforge/trivy")
OUTPUT = Path(".agentforge/supply")
LOCKS = ["uv.lock", "apps/web/pnpm-lock.yaml"]
BASE = Path("ops/lab.Dockerfile")


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def node_licenses() -> dict[str, list[str]]:
    binary = shutil.which("pnpm")
    if not binary:
        raise FileNotFoundError("pnpm")
    raw = subprocess.check_output(
        [binary, "--dir", "apps/web", "licenses", "list", "--json"], timeout=60
    )
    licenses = {
        name: sorted(f"{row['name']}@{version}" for row in rows for version in row["versions"])
        for name, rows in json.loads(raw).items()
    }
    if not licenses:
        raise ValueError("Missing Node license inventory")
    return licenses


def pinned() -> set[str]:
    sources = [Path("compose.yaml"), *Path("ops").glob("*.yaml"), BASE]
    images = set()
    for path in sources:
        for ref in re.findall(r"(?m)^ *(?:image: |FROM )(\S+)", path.read_text(encoding="utf8")):
            if ref in {"agentforge-lab:dev", "runtime-base"}:
                continue
            if not re.fullmatch(r"[a-zA-Z0-9._:/-]+@sha256:[a-f0-9]{64}", ref):
                raise ValueError(f"Unpinned image in {path}")
            images.add(ref)
    if len(images) < 9:
        raise ValueError("Incomplete inventory")
    return images


def classify(
    data: dict[str, Any], name: str, reviews: list[dict[str, str]], today: date
) -> dict[str, Any]:
    """No credentials, file fragments or report bodies in the summary."""
    findings = []
    secrets = licenses = packages = 0
    kinds = set()
    for part in data.get("Results") or []:
        packages += len(part.get("Packages") or [])
        if part.get("Packages"):
            kinds.add(part.get("Type"))
        secrets += len(part.get("Secrets") or [])
        licenses += len(part.get("Licenses") or [])
        for row in part.get("Vulnerabilities") or []:
            key = [name, row["PkgName"], row["InstalledVersion"], row["VulnerabilityID"]]
            severe = row["Severity"] in {"HIGH", "CRITICAL", "UNKNOWN"}
            exceptions = [
                r
                for r in reviews
                if r["key"] == "|".join(key)
                and r["decision"] == "not_affected"
                and r["owner"].strip()
                and r["reason"].strip()
                and date.fromisoformat(r["reviewed"]) <= today < date.fromisoformat(r["expires"])
            ]
            if len(exceptions) > 1:
                raise ValueError("Overlapping decisions")
            findings.append(
                {
                    "key": key,
                    "severity": row["Severity"],
                    "fix": row.get("FixedVersion"),
                    "status": "reviewed" if exceptions else "block" if severe else "advisory",
                }
            )
    missing = not packages or name == "source" and not {"uv", "pnpm"} <= kinds
    status = (
        "FAIL"
        if secrets or any(f["status"] == "block" for f in findings)
        else "BLOCKED"
        if missing
        else "PASS"
    )
    return {
        "component": name,
        "packages": packages,
        "licenses": licenses,
        "secrets": secrets,
        "findings": findings,
        "status": status,
    }


def scan(binary: str, target: str, source: bool, output: Path) -> dict[str, Any]:
    cmd = [binary, "fs"] if source else [binary, "image", "--image-src", "docker"]
    options = [
        "--cache-dir",
        str(CACHE),
        "--offline-scan",
        "--skip-version-check",
        "--disable-telemetry",
        "--skip-db-update",
        "--skip-java-db-update",
        *(["--include-dev-deps"] if source else []),
        "--quiet",
    ]
    for fmt, extension, scanners in (
        ("json", "report", "vuln,secret,license"),
        ("cyclonedx", "cdx", "vuln"),
    ):
        dest = output.with_suffix("." + extension + ".json")
        subprocess.run(
            [
                *cmd,
                *options,
                "--scanners",
                scanners,
                "--format",
                fmt,
                "--output",
                str(dest),
                target,
            ],
            timeout=600,
            capture_output=True,
            check=True,
        )
        if fmt == "cyclonedx" and not json.loads(dest.read_bytes()).get("components"):
            raise ValueError("No inventory")
    return dict(json.loads(output.with_suffix(".report.json").read_bytes()))


def snapshot(folder: Path) -> None:
    paths = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    )
    for raw in paths.split(b"\0"):
        if not raw:
            continue
        path = Path(raw.decode("utf8"))
        if (
            path.is_symlink()
            or not path.resolve().is_relative_to(Path.cwd())
            or ".agentforge" in path.parts
        ):
            raise ValueError("Unexpected path")
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())


def assess(binary: str) -> dict[str, Any]:
    now = datetime.now(UTC)
    data: dict[str, Any] = {
        "status": "BLOCKED",
        "at": now.isoformat(),
        "scanner": VERSION,
        "results": [],
        "inputs": {name: digest(Path(name)) for name in LOCKS},
    }
    try:
        if (
            subprocess.check_output([binary, "--version"], timeout=20).decode().splitlines()[0]
            != "Version: " + VERSION
        ):
            raise ValueError("Version")
        db = json.loads((CACHE / "db/metadata.json").read_bytes())
        data["database"] = {"version": db["Version"], "updated": db["UpdatedAt"]}
        if not timedelta(0) <= now - datetime.fromisoformat(db["UpdatedAt"]) < timedelta(hours=48):
            raise ValueError("Stale database")
        data["pins"] = sorted(pinned())
        data["node_licenses"] = node_licenses()
        data["scope"] = "locked dependencies, source and built application image"
        data["distribution_review"] = "owner_pending"
        decisions = json.loads(Path("ops/supply-reviews.json").read_bytes())
        with TemporaryDirectory() as folder:
            snapshot(Path(folder))
            for name, ref in (("source", folder), ("runtime", "agentforge-lab:dev")):
                if name != "source":
                    ref = (
                        subprocess.check_output(
                            ["docker", "image", "inspect", "--format", "{{.Id}}", ref], timeout=30
                        )
                        .decode()
                        .strip()
                    )
                    data["runtime_id"] = ref
                result = scan(binary, ref, name == "source", OUTPUT / name)
                item = classify(result, name, decisions, now.date())
                item["sbom"] = digest(OUTPUT / (name + ".cdx.json"))
                data["results"].append(item)
        states = {r["status"] for r in data["results"]}
        data["status"] = (
            "FAIL" if "FAIL" in states else "BLOCKED" if "BLOCKED" in states else "PASS"
        )
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        data["pending"] = type(exc).__name__
    return data


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trivy", default="trivy")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.umask(0o077)
    data = assess(args.trivy)
    atomic(OUTPUT / "summary.json", data)
    for result in data["results"]:
        print(
            result["component"],
            result["packages"],
            "packages",
            len(result["findings"]),
            "advisories",
            result["secrets"],
            "secret flags",
        )
    print("Supply chain", data["status"], data.get("pending", ""))
    if data["status"] != "PASS":
        raise SystemExit(2)
    print("Application inventory, vulnerability and secret checks passed")


if __name__ == "__main__":
    main()
