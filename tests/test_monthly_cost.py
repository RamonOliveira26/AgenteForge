import json
from pathlib import Path

import pytest
from monthly_cost import UNITS, estimate


def test_partial_and_complete_estimates() -> None:
    scenario = json.loads(Path("ops/cost.example.json").read_bytes())
    result = estimate(scenario)
    assert result["unknown"] == [
        "compute",
        "postgres",
        "redis",
        "storage",
        "backups",
        "egress",
        "monitoring",
    ]
    assert result["total"] is None
    for key in UNITS:
        scenario["items"][key]["rate"] = "0.10"
    assert estimate(scenario)["total"] == "309.10"
    scenario["items"]["input"].update(quantity="1.5", rate="2")
    assert estimate(scenario)["total"] == "312.10"
    scenario["items"]["energy"].update(quantity="4", rate=None)
    result = estimate(scenario)
    assert result["total"] is None and result["known_subtotal"] == "312.10"
    assert result["unknown"] == ["energy"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("unit", "GB"),
        ("rate", "-0.5"),
        ("rate", "NaN"),
        ("rate", 1),
        ("quantity", "Infinity"),
        ("quantity", "1e30"),
    ],
)
def test_reject_wrong_unit_or_rate(field: str, value: object) -> None:
    scenario = json.loads(Path("ops/cost.example.json").read_bytes())
    scenario["items"]["storage"][field] = value
    with pytest.raises(ValueError):
        estimate(scenario)
