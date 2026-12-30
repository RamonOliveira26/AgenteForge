"""Broker an allowlisted internal service. Only bounded, public tool payloads cross the boundary."""

import logging
from threading import BoundedSemaphore
from time import monotonic
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from packages.core.investigation import Source
from packages.tools.catalog import Capability, Page, Receipt, Registration, register

Endpoint = Literal["http://readers:8120", "http://tickets:8121"]
logger = logging.getLogger("agentforge.tools")
slots = BoundedSemaphore(4)


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capability: Capability
    arguments: dict[str, Any]
    sources: list[Source] = Field(default_factory=list, max_length=256)
    revoked: list[str] = Field(default_factory=list, max_length=256)


class Unavailable(Exception):
    pass


def invoke(job: Envelope, *, transport: httpx.BaseTransport | None = None) -> Page | Receipt:
    cap = job.capability
    expected = register(
        Registration(
            name=cap.name, purpose=cap.purpose, timeout_ms=cap.timeout_ms, max_bytes=cap.max_bytes
        ),
        cap.version,
    )
    if cap != expected:
        raise PermissionError("Not a registered operation")
    if cap.effect != "read":
        raise PermissionError("Separate decision receipt required")
    raw = job.model_dump_json().encode()
    if len(raw) > cap.max_bytes:
        raise ValueError("Payload too large")
    import json

    cap.validate_input(json.dumps(job.arguments).encode())
    started = monotonic()
    timeout = cap.timeout_ms / 1000
    if not slots.acquire(blocking=False):
        raise Unavailable("Busy")
    try:
        with httpx.Client(
            base_url="http://readers:8120",
            transport=transport,
            trust_env=False,
            timeout=timeout,
            follow_redirects=False,
        ) as client, client.stream(
            "POST", "/read", content=raw, headers={"Content-Type": "application/json"}
        ) as response:
            if (
                response.status_code != 200
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise Unavailable("Invalid reader response")
            result = bytearray()
            for chunk in response.iter_bytes():
                if monotonic() - started > timeout:
                    raise Unavailable("Timeout")
                if len(result) + len(chunk) > cap.max_bytes:
                    raise ValueError("Result too large")
                result.extend(chunk)
            return cap.validate_output(bytes(result))
    except httpx.HTTPError:
        raise Unavailable("Reader unavailable") from None
    finally:
        slots.release()
        logger.info(
            "tool=%s revision=%d elapsed_ms=%d",
            cap.name,
            cap.version,
            int((monotonic() - started) * 1000),
        )
