import base64
import binascii
import re
from datetime import UTC
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint

State = Literal["queued", "running", "waiting_approval", "retry_wait",
                "succeeded", "failed", "cancelled", "expired"]
Timestamp = Annotated[AwareDatetime, AfterValidator(lambda dt: dt.astimezone(UTC))]
CaseID = Annotated[str, Field(pattern=r"^INC-[0-9]{3}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Incident(Contract):
    incident_id: CaseID
    title: str
    observed_at: Timestamp


class Run(Contract):
    id: UUID
    incident_id: CaseID
    workflow_version_id: UUID
    strategy: Literal["single", "multi"]
    state: State
    version: int = Field(ge=1)
    created_at: Timestamp


class Event(Contract):
    run_id: UUID
    sequence: int = Field(ge=1)
    occurred_at: Timestamp
    kind: str = Field(min_length=1, max_length=64)


class Page(Contract):
    limit: int = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, max_length=32)

    def after(self) -> int:
        if self.cursor is None:
            return 0
        try:
            value = int.from_bytes(base64.urlsafe_b64decode(self.cursor))
            if value < 1 or value >= 2**63 or self.encode(value) != self.cursor:
                raise ValueError
            return value
        except (ValueError, binascii.Error) as exc:
            raise HTTPException(400) from exc

    @staticmethod
    def encode(sequence: int) -> str:
        return base64.urlsafe_b64encode(sequence.to_bytes(8)).decode("ascii")


class Events(Contract):
    items: list[Event]
    next_cursor: str | None

    @classmethod
    def window(cls, rows: list[Event], page: Page) -> Self:
        after = page.after()
        ordered = sorted((r for r in rows if r.sequence > after), key=lambda r: r.sequence)
        items = ordered[:page.limit]
        more = len(ordered) > len(items)
        return cls(items=items, next_cursor=Page.encode(items[-1].sequence) if more else None)


class Problem(Contract):
    type: str = "about:blank"
    title: str
    status: int
    correlation_id: str


def problem(request: Request, status: int) -> JSONResponse:
    from http import HTTPStatus

    title = HTTPStatus(status).phrase if status in HTTPStatus._value2member_map_ else "Error"
    body = Problem(title=title, status=status, correlation_id=request.state.correlation)
    return JSONResponse(body.model_dump(), status_code=status, media_type="application/problem+json",
                        headers={"X-Correlation-ID": body.correlation_id})


def install_contracts(app: FastAPI) -> None:
    @app.middleware("http")
    async def trace(request: Request, call_next: RequestResponseEndpoint) -> Response:
        header = request.headers.get("X-Correlation-ID", "")
        request.state.correlation = header if re.fullmatch("[0-9a-f]{32}", header) else uuid4().hex
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = request.state.correlation
        return response

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return problem(request, 422)

    @app.exception_handler(HTTPException)
    async def http(request: Request, exc: HTTPException) -> JSONResponse:
        response = problem(request, exc.status_code)
        if exc.status_code == 429:
            response.headers["Retry-After"] = "60"
        return response

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        return problem(request, 500)
