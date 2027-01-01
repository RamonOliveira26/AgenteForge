import logging
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import monotonic

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel
from starlette.middleware.base import RequestResponseEndpoint

from apps.api.agents import registry
from apps.api.approvals import approvals
from apps.api.audit import audit_routes
from apps.api.auth import current, routes
from apps.api.campaigns import campaign_routes
from apps.api.compare import comparisons
from apps.api.contracts import install_contracts
from apps.api.dashboard import dashboard
from apps.api.governance import governance
from apps.api.guard import install_http
from apps.api.inspection import inspection
from apps.api.lab import lab_routes
from apps.api.members import LabDelivery, members
from apps.api.prompts import prompts
from apps.api.showcase import showcase
from apps.api.streams import stream_routes
from apps.api.tools import tools
from apps.api.usage import usage_routes
from apps.api.versions import versions
from apps.api.workflows import workflows
from packages.core.instruments import request_time, serve
from packages.core.runtime import VERSION, Settings, log, ready


class Health(BaseModel):
    status: str


class Version(BaseModel):
    version: str


def redact_query(record: logging.LogRecord) -> bool:
    message = record.getMessage()
    if "?" in message:
        record.msg = re.sub(r"\?\S+", "?[redacted]", message)
        record.args = ()
    return True


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    for client in ("httpx", "httpx2"):
        logging.getLogger(client).addFilter(redact_query)
    serve("api")
    log("api", "started")
    try:
        yield
    finally:
        log("api", "stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    app = FastAPI(title="AgentForge", version=VERSION, lifespan=lifespan)
    app.state.config = config
    install_http(app,config)
    install_contracts(app)

    @app.middleware("http")
    async def measure_request(request:Request,call_next:RequestResponseEndpoint)->Response:
        before=monotonic()
        status=500
        try:
            reply=await call_next(request)
            status=reply.status_code
            return reply
        finally:
            request_time(request.method,request.url.path,status,monotonic()-before)

    if config.operational and config.identity:
        app.include_router(routes(config))
        app.include_router(members(config, None if config.external else LabDelivery()))
        app.include_router(prompts(config))
        app.include_router(versions(config))
        app.include_router(usage_routes(config))
        app.include_router(dashboard(config))
        app.include_router(comparisons(config))
        app.include_router(campaign_routes(config))
        app.include_router(governance(config))
        app.include_router(inspection(config))
        app.include_router(workflows(config))
        if not config.external:
            app.include_router(showcase(config))
        app.include_router(tools(config))
        app.include_router(audit_routes(config))
        if not config.external:
            app.include_router(approvals(config))
        app.include_router(registry(config))

        def signed_in(request: Request) -> None:
            if not current(config, request).authenticated:
                raise HTTPException(401)

        app.include_router(stream_routes(config),dependencies=[Depends(signed_in)])
        app.include_router(lab_routes(config), dependencies=[Depends(signed_in)])

    @app.get("/healthz")
    def health() -> Health:
        return Health(status="ok")

    @app.get("/readyz", responses={503: {"model": Health}})
    def readiness(response: Response) -> Health:
        if not ready(config):
            response.status_code = 503
            return Health(status="unavailable")
        return Health(status="ready")

    @app.get("/version")
    def version(response: Response) -> Version:
        revision = os.environ.get("AF_BUILD_REVISION", "development")
        if re.fullmatch(r"[0-9a-f]{40}|preview-[0-9a-f]{64}|development", revision):
            response.headers["X-AgentForge-Revision"] = revision
        return Version(version=VERSION)

    return app


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(format="%(message)s", level=logging.INFO)
    uvicorn.run(create_app(), host="127.0.0.1", port=8100, access_log=False)
