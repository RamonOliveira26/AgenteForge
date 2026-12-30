"""Unprivileged, network-internal synthetic reader. No database or provider credentials."""

import json

from fastapi import FastAPI, HTTPException, Request

from packages.tools.catalog import Page, Query, Registration, register
from packages.tools.executor import Envelope
from packages.tools.readers import select

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.post("/read")
async def dispatch(request: Request) -> Page:
    length = request.headers.get("content-length", "")
    if (
        not length.isdecimal()
        or len(length) > 6
        or int(length) > 65536
        or "transfer-encoding" in request.headers
    ):
        raise HTTPException(413)
    try:
        raw = await request.body()
        job = Envelope.model_validate_json(raw)
        cap = job.capability
        if len(raw) > cap.max_bytes or cap.effect != "read":
            raise HTTPException(403)
        expected = register(
            Registration(
                name=cap.name,
                purpose=cap.purpose,
                timeout_ms=cap.timeout_ms,
                max_bytes=cap.max_bytes,
            ),
            cap.version,
        )
        if cap != expected:
            raise HTTPException(403)
        query = cap.validate_input(json.dumps(job.arguments).encode())
        if not isinstance(query, Query):
            raise HTTPException(403)
        result = select(cap.name, query, cap.version, job.sources, set(job.revoked))
        cap.validate_output(result.model_dump_json().encode())
        return result
    except ValueError:
        raise HTTPException(422) from None
