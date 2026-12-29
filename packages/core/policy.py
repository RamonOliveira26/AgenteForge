from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

GRANTS = {
    "Admin": frozenset({"read", "execute", "edit", "publish", "approve", "budget", "manage", "audit"}),
    "Builder": frozenset({"read", "edit", "publish"}),
    "Operator": frozenset({"read", "execute"}),
    "Approver": frozenset({"read", "approve"}),
    "Auditor": frozenset({"read", "audit"}),
    "Viewer": frozenset({"read"}),
}


@dataclass(frozen=True)
class Actor:
    tenant_id: UUID
    user_id: UUID
    roles: tuple[str, ...]


def allowed(roles: Iterable[str], action: str, *, active: bool,
            actor: UUID | None = None, requester: UUID | None = None) -> bool:
    if not active:
        return False
    if action == "approve" and (not actor or not requester or actor == requester):
        return False
    return any(action in GRANTS.get(role, frozenset()) for role in roles)
