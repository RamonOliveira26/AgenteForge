"""Link each critical decision to a local pytest function without importing tests."""

import ast
import json
import os
import re
import subprocess
from pathlib import Path

REGISTRY = Path("docs/project/risk.md")
AREAS = {"identity", "input", "models", "tools", "queue", "export", "build", "operations"}


def validate(body: str) -> int:
    found = set()
    count = 0
    for row in body.splitlines():
        if not row.startswith("|") or row.startswith(("| Boundary ", "|---")):
            continue
        fields = [field.strip() for field in row.strip("|").split("|")]
        if len(fields) != 8 or not all(fields):
            raise ValueError("Incomplete control or missing test")
        area, _, _, _, _, severity, node, _ = fields
        if area not in AREAS or severity not in {"critical", "high", "medium"}:
            raise ValueError("Unknown risk class")
        if severity == "critical":
            found.add(area)
        ref = re.fullmatch(r"(tests/test_\w+\.py)::(test_\w+)", node)
        if not ref or not Path(ref[1]).is_file():
            raise ValueError("Invalid test reference")
        definitions = ast.parse(Path(ref[1]).read_text(encoding="utf8")).body
        if not any(
            isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == ref[2]
            for f in definitions
        ):
            raise ValueError("Missing test function")
        count += 1
    if found != AREAS:
        raise ValueError("Missing critical boundary")
    return count


def permissions() -> None:
    env = {
        **os.environ,
        **{k: "fixture" for k in ("DB_PASSWORD", "QUEUE_PASSWORD", "APP_PASSWORD")},
    }
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            "compose.yaml",
            "--profile",
            "maintenance",
            "config",
            "--format",
            "json",
        ],
        env=env,
        capture_output=True,
        check=True,
    )
    config = json.loads(result.stdout)
    services = config["services"]
    assert Path("ops/lab.Dockerfile").read_text().strip().endswith("USER 65532:65532")
    for role in ("api", "worker", "migrate"):
        spec = services[role]
        assert spec["read_only"] and not spec.get("privileged")
        assert spec.get("user", "65532:65532") == "65532:65532"
        assert "ALL" in spec["cap_drop"] and not spec.get("cap_add")
        assert "no-new-privileges:true" in spec["security_opt"]
        assert not spec.get("volumes")
        principal = "forge" if role == "migrate" else "forge_app"
        assert spec["environment"]["AF_DATABASE_URL"].startswith("postgresql://" + principal + ":")
        assert ("AF_RUNTIME_PASSWORD" in spec["environment"]) == (role == "migrate")
    assert "actions" not in services["api"]["networks"]
    assert all(config["networks"][name].get("internal") for name in services["worker"]["networks"])
    print("Base API, worker and maintenance permission checks passed")


if __name__ == "__main__":
    print("Critical boundary mappings passed", validate(REGISTRY.read_text(encoding="utf8")))
    permissions()
