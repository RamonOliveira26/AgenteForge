from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

from apps.api.audit import audit_routes
from apps.api.auth import current, routes
from apps.api.contracts import install_contracts
from apps.api.guard import install_http
from apps.api.lab import lab_routes
from apps.api.members import LabDelivery, members
from packages.core.runtime import VERSION, Settings, log, ready


class Health(BaseModel):
    status: str


class Version(BaseModel):
    version: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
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
    if config.profile == "lab" and config.local_demo:
        if config.lab_oidc:
            app.include_router(routes(config))
            app.include_router(members(config, LabDelivery()))
            app.include_router(audit_routes(config))

            def signed_in(request: Request) -> None:
                if not current(config, request).authenticated:
                    raise HTTPException(401)

            app.include_router(lab_routes(config), dependencies=[Depends(signed_in)])
        else:
            app.include_router(lab_routes(config))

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
    def version() -> Version:
        return Version(version=VERSION)

    return app


if __name__ == "__main__":
    import logging

    import uvicorn

    logging.basicConfig(format="%(message)s", level=logging.INFO)
    uvicorn.run(create_app(), host="127.0.0.1", port=8100, access_log=False)
