from pathlib import Path

import pytest
from check_ci import FILE
from check_ci import validate as validate_ci
from check_freeze import contract, descriptor, validate


def test_frozen_inputs() -> None:
    contract()
    index = Path("release/evidence.md").read_text(encoding="utf8")
    with pytest.raises(ValueError):
        validate(descriptor(), index.replace("| R6 |", "| R7 |"))
    for group, key, value in [
        ("configuration", "paid_usage_default_usd", 1),
        ("criteria", "core_coverage_min_pct", 80),
        ("rollback", "destructive_restore", "automatic"),
        ("checklist", "R8", ""),
    ]:
        data = descriptor()
        data[group][key] = value
        with pytest.raises(ValueError):
            validate(data, index)
    data = descriptor()
    data["criteria"]["model"]["cause_min_pct"] = 45
    with pytest.raises(ValueError):
        validate(data, index)
    data = descriptor()
    data["assets"].pop()
    with pytest.raises(ValueError):
        validate(data, index)
    with pytest.raises(ValueError):
        validate_ci(FILE.read_text(encoding="utf8").replace("PHASE=10", "PHASE=9"))
