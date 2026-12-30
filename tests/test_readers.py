import json
from datetime import timedelta
from pathlib import Path

import pytest

from packages.core.investigation import Source
from packages.tools.catalog import Name, Query
from packages.tools.readers import select


def test_synthetic_readers() -> None:
    inputs = json.loads(Path("examples/incidents/lab.json").read_text(encoding="utf8"))
    sources = [Source.model_validate(s) for s in inputs[0]["sources"]]
    sources.reverse()
    body = Query.model_validate(
        {"incident_id": "INC-001", "start": "2026-04-01T08:00:00Z", "end": "2026-04-01T10:00:00Z"}
    )
    readers: list[Name] = ["logs", "deployments", "metrics"]
    observed = {
        item.source.id for name in readers for item in select(name, body, 1, sources, set()).items
    }
    assert {"deploy-17", "log-042", "metric-09"} <= observed
    assert not select("logs", body, 1, sources, {"log-042"}).items
    assert not select(
        "metrics",
        body.model_copy(update={"end": body.start + timedelta(seconds=30)}),
        1,
        sources,
        set(),
    ).items
    first = select("metrics", body.model_copy(update={"limit": 1}), 1, sources, set())
    assert first.cursor == 1 and first.items[0].source.id == "metric-07"
    assert (
        select("metrics", body.model_copy(update={"cursor": 1}), 1, sources, set())
        .items[0]
        .source.id
        == "metric-09"
    )
    with pytest.raises(ValueError):
        Query.model_validate({**body.model_dump(), "limit": 101})
    with pytest.raises(ValueError):
        Query.model_validate({**body.model_dump(), "end": body.start})
