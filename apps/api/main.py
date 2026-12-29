from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from pydantic import BaseModel

from apps.api.contracts import install_contracts
from apps.api.lab import lab_routes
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
    install_contracts(app)
    if config.profile == "lab" and config.local_demo:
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
