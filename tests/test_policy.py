from itertools import product
from uuid import uuid4

import pytest

from packages.core.policy import allowed

MATRIX = {
    "read": "Admin Builder Operator Approver Auditor Viewer",
    "edit": "Admin Builder",
    "execute": "Admin Operator",
    "publish": "Admin Builder",
    "approve": "Admin Approver",
    "budget": "Admin",
    "manage": "Admin",
    "audit": "Admin Auditor",
    "unknown": "",
}


@pytest.mark.parametrize(("role", "action"), list(product(
    ["Admin", "Builder", "Operator", "Approver", "Auditor", "Viewer", "Unknown"], MATRIX
)))
def test_matrix(role: str, action: str) -> None:
    person, owner = uuid4(), uuid4()
    assert allowed([role], action, active=True, actor=person, requester=owner) == (
        role in MATRIX[action].split()
    )
    assert not allowed([role], action, active=False, actor=person, requester=owner)


def test_combination_and_self_approval() -> None:
    person = uuid4()
    roles = ["Operator", "Approver"]
    assert allowed(roles, "execute", active=True)
    assert allowed(roles, "approve", active=True, actor=person, requester=uuid4())
    assert not allowed(["Admin", *roles], "approve", active=True, actor=person, requester=person)
    assert not allowed(["Admin"], "approve", active=True)
