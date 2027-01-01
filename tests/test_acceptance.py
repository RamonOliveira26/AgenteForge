"""Check release evidence mapping against files shipped in this checkout."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def validate_matrix(text: str) -> None:
    rows = [line.split(" | ") for line in text.splitlines() if re.match(r"^\| \d{3} ", line)]
    if [row[0] for row in rows] != [f"| {i:03}" for i in range(1, 93)]:
        raise ValueError("Requirements missing, repeated or out of order")
    seen = set()
    for step, requirement, delivery, proof, receipt in rows:
        commit = re.search(r"/AgenteForge/commit/([a-f0-9]{40})\)", delivery)
        if not requirement.strip() or not commit or commit[1] in seen:
            raise ValueError("Missing requirement or unique implementation")
        seen.add(commit[1])
        if receipt != f"`{step[2:]}/receipt.json` |":
            raise ValueError("Wrong receipt")
        for link in [delivery, proof]:
            refs = re.findall(r"\]\(\.\./\.\./([^()]+)\)", link)
            if len(refs) != 1:
                raise ValueError("Missing reference")
            target = (ROOT / refs[0]).resolve()
            if not target.is_relative_to(ROOT) or not target.is_file() or not target.stat().st_size:
                raise ValueError("Invalid reference")
            if link == proof and not refs[0].startswith(
                ("scripts/check_", "tests/", "apps/web/e2e/")
            ):
                raise ValueError("Expected a regression test")
    if re.findall(r"(?m)^\| (R\d+) ", text) != [f"R{i}" for i in range(1, 9)]:
        raise ValueError("Missing release checks")


def test_all_requirements_have_proof() -> None:
    text = (ROOT / "docs/project/acceptance.md").read_text(encoding="utf8")
    validate_matrix(text)
    for broken in ["| 064 |", "| R8 |", "092/receipt.json", "tests/test_runtime.py"]:
        with pytest.raises(ValueError):
            validate_matrix(text.replace(broken, "missing"))


def test_public_results_identify_model_failure() -> None:
    for doc, limit in [
        ("README.md", "failed the release criteria"),
        ("README.pt-BR.md", "abaixo dos critérios"),
    ]:
        text = (ROOT / doc).read_text(encoding="utf8")
        assert limit in text and "Llama 3.2" in text and "95%" in text
        assert "docs/project/benchmark.md" in text
