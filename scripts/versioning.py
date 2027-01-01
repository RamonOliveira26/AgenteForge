"""Verify every published version surface against the root Python project."""

import ast
import json
import re
import tomllib
from importlib import import_module
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    "agentforge.tgz",
    "release-manifest.json",
    "provenance.json",
    "SHA256SUMS",
    *(role + ".cdx.json" for role in ("api", "web", "worker", "migrate")),
}
HEADINGS = ["Scope", "Upgrade", "Compatibility", "Limitations", "Configuration", "Artifacts"]
SECRET = re.compile(
    r"(?i)(?:-----BEGIN [^\n]*PRIVATE KEY|gh[pousr]_[\w-]{20}|github_pat_[\w-]{20}|"
    r"(?:password|api[_-]?key|token|secret)\s*[:=]\s*[^\s]{4,}|://[^/\s]+:[^/\s]+@|"
    r"bearer\s+[a-z0-9._-]{12,})"
)


def surfaces() -> dict[str, str]:
    def version(path: str) -> str:
        return str(tomllib.loads((ROOT / path).read_text(encoding="utf8"))["project"]["version"])

    result = {
        p: version(p)
        for p in (
            "pyproject.toml",
            "apps/api/pyproject.toml",
            "apps/worker/pyproject.toml",
            "packages/core/pyproject.toml",
        )
    }
    result["web"] = json.loads((ROOT / "apps/web/package.json").read_bytes())["version"]
    result["OpenAPI"] = json.loads((ROOT / "docs/api/openapi.json").read_bytes())["info"]["version"]
    source = ast.parse((ROOT / "packages/core/runtime.py").read_text(encoding="utf8"))
    (result["runtime"],) = [
        ast.literal_eval(s.value)
        for s in source.body
        if isinstance(s, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in s.targets)
    ]
    for name in ("agentforge", "bootstrap"):
        chart = import_module("yaml").safe_load(
            (ROOT / f"deploy/{name}/Chart.yaml").read_text(encoding="utf8")
        )
        result[name] = chart["version"]
        if name == "agentforge":
            result["chart application"] = chart["appVersion"]
    return result


def check(versions: dict[str, str], metadata: dict[str, Any], body: str) -> None:
    version = versions["pyproject.toml"]
    if version != "1.0.0" or set(versions.values()) != {version}:
        raise ValueError("Version mismatch")
    if (
        set(metadata) != {"version", "publication", "assets", "compatibility"}
        or metadata["version"] != version
    ):
        raise ValueError("Unknown release schema")
    if metadata["publication"] != "requires-owner-approval":
        raise ValueError("Publication may only be authorized outside the source tree")
    if metadata["compatibility"] != {"api": "v1", "database": "0033", "checkpoint": 1}:
        raise ValueError("Compatibility contract changed")
    if (
        metadata["assets"] != sorted(ASSETS)
        or set(re.findall(r"(?m)^- `([^\n`]+)`$", body)) != ASSETS
    ):
        raise ValueError("Unverified release assets")
    if (
        not body.startswith("# AgentForge " + version + "\n")
        or re.findall(r"(?m)^## (.+)$", body) != HEADINGS
    ):
        raise ValueError("Invalid release notes")
    if any(not s.partition("\n")[2].strip() for s in body.split("\n## ")[1:]):
        raise ValueError("Empty release notes section")
    if SECRET.search(body + json.dumps(metadata)):
        raise ValueError("Potential credential in release")


def verify() -> None:
    folder = ROOT / "release"
    for path in [ROOT / "CHANGELOG.md", *folder.rglob("*")]:
        if path.is_symlink() or (path.is_file() and SECRET.search(path.read_text(encoding="utf8"))):
            raise ValueError("Unsafe release input")
    check(
        surfaces(),
        json.loads((folder / "metadata.json").read_bytes()),
        (folder / "notes.md").read_text(encoding="utf8"),
    )
    print("Version, compatibility, release notes and asset names passed")


if __name__ == "__main__":
    verify()
