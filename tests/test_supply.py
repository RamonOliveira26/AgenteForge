from datetime import date
from pathlib import Path

from supply import assess, classify, pinned


def test_absent_scanner(tmp_path: Path) -> None:
    result = assess(str(tmp_path / "missing"))
    assert result["status"] == "BLOCKED" and result["pending"] == "FileNotFoundError"
    assert len(pinned()) >= 9


def test_failure_and_expiring_review() -> None:
    day = date(2026, 1, 1)
    sample = {
        "Results": [
            {
                "Packages": [{"Name": "sample"}],
                "Type": "library",
                "Vulnerabilities": [
                    {
                        "PkgName": "sample",
                        "InstalledVersion": "1.0",
                        "VulnerabilityID": "TEST-01",
                        "Severity": "HIGH",
                    }
                ],
            }
        ]
    }
    assert classify(sample, "runtime", [], day)["status"] == "FAIL"
    review = {
        "key": "runtime|sample|1.0|TEST-01",
        "decision": "not_affected",
        "reviewed": "2026-01-01",
        "expires": "2026-01-10",
        "owner": "test",
        "reason": "Fixture has no executable code",
    }
    assert classify(sample, "runtime", [review], day)["status"] == "PASS"
    assert classify(sample, "runtime", [review], date(2026, 1, 10))["status"] == "FAIL"
    assert classify({"Results": [{"Secrets": [{}]}]}, "runtime", [], day)["status"] == "FAIL"
    assert classify({}, "source", [], day)["status"] == "BLOCKED"
