import re
from pathlib import Path

from check_docs import ROOT, validate


def test_alert_ownership_and_runbook_links() -> None:
    rules = Path("ops/alerts/rules.yaml").read_text(encoding="utf8")
    cases = Path("ops/alerts/examples.yaml").read_text(encoding="utf8")
    manual = Path("docs/operations/runbooks.md").read_text(encoding="utf8")
    alerts = Path("docs/operations/alerts.md").read_text(encoding="utf8")
    # Require one explicit target per rule, including alertmanager test cases.
    blocks = re.split(r"(?m)^\s*- alert: ", rules)[1:]
    assert len(blocks) >= 6
    assert len(blocks) == len(re.findall(r"(?m)^\s*runbook:", cases))
    for block in blocks:
        name = block.splitlines()[0].strip()
        (service,) = re.findall(r"(?m)^ +service: (\w+)$", block)
        (severity,) = re.findall(r"(?m)^ +severity: (\w+)$", block)
        (target,) = re.findall(r"(?m)^ +runbook: (\S+)$", block)
        assert target == f"docs/operations/alerts.md#{name.lower()}"
        assert cases.count("runbook: " + target + "\n") == 1
        validate(ROOT / "README.md", f"[{name}]({target})")
        assert "(" + target.removeprefix("docs/operations/") + ")" in manual
        assert f"## {name}\n\n{service} · {severity}" in alerts
