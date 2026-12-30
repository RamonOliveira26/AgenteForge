"""Closed capabilities. Client input never names code, hosts, SQL or file paths."""

from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from packages.core.investigation import Source

Name = Literal["logs", "metrics", "deployments", "procedures", "ticket"]
Scope = Literal["evidence:read", "ticket:write"]


class Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Query(Strict):
    incident_id: str = Field(pattern=r"^INC-[0-9]{3}$")
    start: AwareDatetime
    end: AwareDatetime
    cursor: int = Field(default=0, ge=0, le=10000)
    limit: int = Field(default=20, ge=1, le=100)

    @model_validator(mode="after")
    def valid_window(self) -> Self:
        if not 0 < (self.end - self.start).total_seconds() <= 86400 * 7:
            raise ValueError("Time window outside policy")
        return self


class Ticket(Strict):
    incident_id: str = Field(pattern=r"^INC-[0-9]{3}$")
    operation: Literal["request_reprocessing"]


class Receipt(Strict):
    key: str = Field(min_length=1, max_length=128)
    state: Literal["created", "compensated"]


class Evidence(Strict):
    origin: Name
    revision: int = Field(ge=1)
    source: Source


class Page(Strict):
    items: list[Evidence] = Field(max_length=100)
    cursor: int | None = Field(default=None, ge=0, le=10000)


class Registration(Strict):
    name: Name
    purpose: str = Field(min_length=1, max_length=160)
    timeout_ms: int = Field(default=1500, ge=50, le=5000)
    max_bytes: int = Field(default=32768, ge=256, le=65536)


class Capability(Registration):
    version: int = Field(ge=1)
    scope: Scope
    approval: Literal["required", "none"]
    effect: Literal["read", "simulated_write"]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]

    def validate_input(self, raw: bytes) -> Query | Ticket:
        if len(raw) > self.max_bytes:
            raise ValueError("Tool input too large")
        return (
            Ticket.model_validate_json(raw)
            if self.name == "ticket"
            else Query.model_validate_json(raw)
        )

    def validate_output(self, raw: bytes) -> Page | Receipt:
        if len(raw) > self.max_bytes:
            raise ValueError("Tool output too large")
        return (
            Receipt.model_validate_json(raw)
            if self.name == "ticket"
            else Page.model_validate_json(raw)
        )


def register(body: Registration, version: int) -> Capability:
    writes = body.name == "ticket"
    return Capability(
        **body.model_dump(),
        version=version,
        scope="ticket:write" if writes else "evidence:read",
        approval="required" if writes else "none",
        effect="simulated_write" if writes else "read",
        input_schema=(Ticket if writes else Query).model_json_schema(),
        output_schema=(Receipt if writes else Page).model_json_schema(),
    )


def check(
    cap: Capability,
    *,
    user: set[str],
    tenant: set[str],
    agent: set[str],
    revoked: bool,
    approved: bool = False,
) -> None:
    if (
        revoked
        or cap.scope not in user & tenant & agent
        or (cap.approval == "required" and not approved)
    ):
        raise PermissionError("Capability not granted")
