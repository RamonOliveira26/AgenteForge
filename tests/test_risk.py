import re
from pathlib import Path

import pytest
from check_risk import REGISTRY, validate


def test_missing_reference() -> None:
    body = REGISTRY.read_text(encoding="utf8")
    assert validate(body) >= 11
    node = "tests/test_tokens.py::test_signed_identity_claims"
    for replacement in ("", "../outside", "tests/test_tokens.py::test_missing"):
        with pytest.raises(ValueError):
            validate(body.replace(node, replacement))
    with pytest.raises(ValueError, match="boundary"):
        validate("\n".join(r for r in body.splitlines() if not r.startswith("| queue ")))


def test_build_permissions() -> None:
    content = Path(".github/workflows/check.yml").read_text(encoding="utf8")
    assert re.search(r"(?m)^permissions:\n  contents: read\njobs:", content)
    assert content.count("permissions:") == 1 and "persist-credentials: false" in content
    assert "pull_request_target" not in content and "secrets." not in content
    actions = re.findall(r"uses: (\S+)", content)
    assert actions and all(re.fullmatch(r"actions/[\w-]+@[a-f0-9]{40}", a) for a in actions)
