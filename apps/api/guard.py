import asyncio
import hmac
import secrets
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from redis import Redis
from redis.exceptions import RedisError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from apps.api.auth import ORIGIN
from apps.api.contracts import problem
from packages.core.policy import Actor
from packages.core.runtime import Settings

MAX_BODY = 65536
WINDOW = """
local hits = redis.call('INCR',KEYS[1])
if hits == 1 then redis.call('EXPIRE',KEYS[1],60) end
return hits
"""


def limit(config: Settings, actor: Actor, write: bool) -> None:
    if not config.redis_url:
        raise HTTPException(503)
    key = f"quota:{actor.tenant_id}:{actor.user_id}:{int(write)}"
    try:
        with Redis.from_url(config.redis_url.get_secret_value(),socket_timeout=1,
                            socket_connect_timeout=1) as redis:
            hits: Any = redis.eval(WINDOW,1,key)
            if int(hits)> (60 if write else 300):
                raise HTTPException(429,headers={"Retry-After":"60"})
    except (OSError, RedisError, ValueError) as exc:
        raise HTTPException(503) from exc


def install_http(app: FastAPI, config: Settings) -> None:
    key = secrets.token_bytes(32)
    if config.external:
        if not config.session_secret or not config.identity or not ORIGIN.startswith("https://"):
            raise ValueError("Missing external identity or session binding")
        key=bytes.fromhex(config.session_secret.get_secret_value())
        if len(key)!=32:
            raise ValueError("Expected a 32-byte session secret")

    def proof(request: Request) -> str:
        cookie = request.cookies.get("af_session","")
        return hmac.digest(key, cookie.encode(), "sha256").hex()

    @app.get("/api/v1/csrf")
    def csrf(request: Request, response: Response) -> dict[str, str]:
        response.headers["Cache-Control"]="no-store"
        return {"token":proof(request)}

    @app.middleware("http")
    async def protect(request: Request, call_next: RequestResponseEndpoint) -> Response:
        origin = request.headers.get("origin")
        if origin and origin != ORIGIN:
            return problem(request,403)
        if request.method not in {"GET","OPTIONS","HEAD"}:
            size = request.headers.get("content-length","")
            if not size.isdecimal() or request.headers.get("transfer-encoding"):
                return problem(request,411)
            if int(size)>MAX_BODY:
                return problem(request,413)
            if config.identity:
                supplied = request.headers.get("x-csrf-token","")
                if origin!=ORIGIN or not hmac.compare_digest(proof(request).encode(), supplied.encode()):
                    return problem(request,403)
        try:
            async with asyncio.timeout(30):
                response = await call_next(request)
        except TimeoutError:
            return problem(request,504)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Content-Security-Policy"]="frame-ancestors 'none'"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"]="no-store"
        return response

    app.add_middleware(CORSMiddleware, allow_origins=[ORIGIN],allow_credentials=True,
                       allow_methods=["GET","POST","PUT","PATCH","DELETE"],
                       allow_headers=["Content-Type","X-CSRF-Token","Idempotency-Key","X-Correlation-ID","Last-Event-ID"])
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost",ORIGIN.split("/")[2].split(":")[0]] + ([] if config.database_url and config.profile != "test" else ["testserver"]))
