"""Mount one private credential per tenant and capability. No value cache."""
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import SecretStr

Scope = Literal["inference", "ticket", "evaluation"]


@dataclass(frozen=True)
class SecretRef:
    tenant_id: UUID
    purpose: Scope
    name: str


class Resolver:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve(strict=True)

    def read(self, ref: SecretRef, tenant: UUID, purpose: Scope) -> SecretStr:
        if tenant != ref.tenant_id or purpose != ref.purpose:
            raise PermissionError("Credential scope denied")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", ref.name) or purpose not in {
                "inference", "ticket", "evaluation"}:
            raise PermissionError("Invalid credential reference")
        try:
            target = self.root / str(tenant) / purpose / ref.name
            if target.resolve(strict=True) != target:
                raise PermissionError
            with target.open("rb") as source:
                value = source.read(8193)
            if not value.strip() or len(value) > 8192:
                raise ValueError
            return SecretStr(value.decode("utf8").strip())
        except (OSError, ValueError, RuntimeError):
            raise PermissionError("Credential unavailable") from None
