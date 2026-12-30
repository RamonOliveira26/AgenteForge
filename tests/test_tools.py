import pytest
from pydantic import ValidationError

from packages.tools.catalog import Query, Registration, check, register


def test_authority_and_validation() -> None:
    cap = register(Registration(name="logs", purpose="Inspect logs"), 1)
    scope = {"evidence:read"}
    check(cap, user=scope, tenant=scope, agent=scope, revoked=False)
    for user, tenant, agent, revoked in [
        (set(), scope, scope, False),
        (scope, set(), scope, False),
        (scope, scope, set(), False),
        (scope, scope, scope, True),
    ]:
        with pytest.raises(PermissionError):
            check(cap, user=user, tenant=tenant, agent=agent, revoked=revoked)
    with pytest.raises(ValidationError):
        cap.validate_input(b'{"url":"external","incident_id":"INC-001"}')
    assert isinstance(
        cap.validate_input(
            b'{"incident_id":"INC-001","start":"2026-04-01T08:00:00Z","end":"2026-04-01T09:00:00Z"}'
        ),
        Query,
    )
    with pytest.raises(ValueError):
        cap.validate_output(b" " * 70000)
    ticket = register(Registration(name="ticket", purpose="Local ticket"), 1)
    writes = {"ticket:write"}
    with pytest.raises(PermissionError):
        check(ticket, user=writes, agent=writes, tenant=writes, revoked=False)
