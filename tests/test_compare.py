from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from apps.api.compare import Side, compare


def test_pair() -> None:
    a = Side(
        id=uuid4(),
        incident_id="INC-001",
        strategy="single",
        workflow_version_id=uuid4(),
        agent_version=uuid4(),
        first_ms=None,
        duration_ms=1000,
        amount=Decimal("0.1"),
        currency="USD",
        model="lab",
        citations=[],
        finding="insufficient_evidence",
    )
    b = a.model_copy(update={"id": uuid4(), "amount": Decimal("0.2")})
    assert compare(a, b).cost_difference == Decimal("0.1")
    for change in ({"model": "other"}, {"currency": "EUR"}, {"amount": None}):
        assert compare(a, b.model_copy(update=change)).cost_difference is None
    with pytest.raises(HTTPException):
        compare(a, b.model_copy(update={"incident_id": "INC-002"}))
    with pytest.raises(HTTPException):
        compare(a, a)


@pytest.mark.parametrize("cutoff", [1, 3])
def test_revocation_while_assembling_export(monkeypatch: pytest.MonkeyPatch, cutoff: int) -> None:
    """Inject the policy change between the route's two checks."""
    from contextlib import nullcontext

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from apps.api import compare as api
    from packages.core.runtime import Settings

    revoked = False
    calls = 0

    def policy(*args: object) -> None:
        if revoked:
            raise HTTPException(403)

    def run(_conn: object, identifier: UUID) -> Side:
        nonlocal revoked, calls
        calls += 1
        revoked = calls >= cutoff
        return Side(
            id=identifier,
            incident_id="INC-001",
            strategy="single",
            workflow_version_id=uuid4(),
            agent_version=uuid4(),
            first_ms=12,
            duration_ms=23,
            amount=None,
            currency=None,
            model=None,
            citations=[],
            finding="insufficient_evidence",
        )

    monkeypatch.setattr(api, "local_scope", lambda config: nullcontext())
    monkeypatch.setattr(api, "authorize", policy)
    monkeypatch.setattr(api, "read", run)
    app = FastAPI()
    app.include_router(api.comparisons(Settings()))
    response = TestClient(app).get(
        "/api/v1/compare/export", params={"left": str(uuid4()), "right": str(uuid4())}
    )
    assert revoked and response.status_code == 403 and "INC-001" not in response.text


def test_export_requires_every_source() -> None:
    from typing import cast

    from apps.api.compare import read
    from packages.storage.usage import Connection

    class Incomplete:
        def execute(self, *args: object) -> "Incomplete":
            return self

        def fetchone(self) -> dict[str, object]:
            return {
                "revoked": ["missing"],
                "sources": [],
                "payload": {
                    "finding": "schema_mismatch",
                    "confidence": "supported",
                    "citations": ["missing"],
                    "limitations": "For test",
                    "next_action": "Review",
                },
            }

    with pytest.raises(HTTPException) as denied:
        read(cast(Connection, Incomplete()), uuid4())
    assert denied.value.status_code == 409
