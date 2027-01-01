"""Authorization-code flow for a configured issuer. Only opaque handles cross the browser boundary."""
import base64
import hashlib
import os
import re
import secrets
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from packages.core.runtime import Settings
from packages.storage.lab import connect


def trusted_origin(value: str) -> str:
    if value == "http://127.0.0.1:5173":
        return value
    if len(value)>208 or not re.fullmatch(r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",value):
        raise ValueError("Expected a single HTTPS origin")
    return value


ORIGIN = trusted_origin(os.getenv("AF_PUBLIC_ORIGIN","http://127.0.0.1:5173"))
ISSUER = "http://127.0.0.1:18180/realms/forge"
INTERNAL = "http://identity:8080/realms/forge/protocol/openid-connect"
CALLBACK = ORIGIN + "/api/v1/auth/callback"
CLIENT = "agentforge"


class Session(BaseModel):
    authenticated: bool
    subject: str | None = None


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def cookie(response: Response, name: str, value: str, age: int) -> None:
    response.set_cookie(name, value, max_age=age, path="/api/v1", httponly=True, samesite="lax", secure=ORIGIN.startswith("https://"))


def verify_id(token: str, keys: dict[str, Any], nonce: str, issuer: str = ISSUER) -> str:
    kid = jwt.get_unverified_header(token)["kid"]
    key = next(k for k in keys["keys"] if k["kid"] == kid and k.get("use") == "sig"
               and k["kty"] == "RSA" and k["alg"] == "RS256")
    claims = jwt.decode(token, jwt.PyJWK.from_dict(key).key, algorithms=["RS256"],
                        audience=CLIENT, issuer=issuer,
                        options={"require": ["sub", "exp", "iat", "aud", "iss", "nonce"]})
    if not secrets.compare_digest(nonce, claims["nonce"]) or claims.get("azp", CLIENT) != CLIENT:
        raise ValueError("Invalid token binding")
    return str(claims["sub"])


def issuer(config: Settings) -> str:
    if config.external:
        if (not config.oidc_issuer or not ORIGIN.startswith("https://") or config.oidc_issuer!=os.getenv("AF_APPROVED_ISSUER")):
            raise ValueError("Public HTTPS and configured issuer required")
        return config.oidc_issuer
    return ISSUER


def current(config: Settings, request: Request) -> Session:
    handle = request.cookies.get("af_session", "")
    if not handle:
        return Session(authenticated=False)
    with connect(config) as conn:
        row = conn.execute("""
            SELECT subject FROM web_sessions WHERE id=%s AND expires_at>now() AND issuer=%s
        """, (digest(handle), issuer(config))).fetchone()
        return Session(authenticated=True, subject=row["subject"]) if row else Session(authenticated=False)


def routes(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/auth")
    authority=issuer(config)
    exchange=authority+"/protocol/openid-connect" if config.external else INTERNAL

    @router.get("/login")
    def login(return_to: Literal["/"] = "/") -> RedirectResponse:
        state, nonce, verifier = (secrets.token_urlsafe(48) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        with connect(config) as conn:
            conn.execute("DELETE FROM login_attempts WHERE expires_at<=now()")
            conn.execute("""
                INSERT INTO login_attempts (id,nonce,verifier) VALUES (%s,%s,%s)
            """, (digest(state), nonce, verifier))
        params = urlencode({"client_id": CLIENT, "response_type": "code", "scope": "openid", "prompt": "login",
                                "redirect_uri": CALLBACK, "state": state, "nonce": nonce,
                                "code_challenge": challenge.decode().rstrip("="),
                                "code_challenge_method": "S256"})
        response = RedirectResponse(authority + "/protocol/openid-connect/auth?" + params, 303)
        cookie(response, "af_flow", state, 300)
        return response

    @router.get("/callback")
    def callback(request: Request, code: str, state: str) -> RedirectResponse:
        if not state or not secrets.compare_digest(state.encode(), request.cookies.get("af_flow", "").encode()):
            raise HTTPException(400)
        with connect(config) as conn:
            flow = conn.execute("""
                DELETE FROM login_attempts WHERE id=%s AND expires_at>now() RETURNING nonce, verifier
            """, (digest(state),)).fetchone()
        if not flow:
            raise HTTPException(400)
        try:
            with httpx.Client(timeout=8, trust_env=False) as client:
                tokens = client.post(exchange + "/token", data={
                    "grant_type": "authorization_code", "code": code, "client_id": CLIENT,
                    "redirect_uri": CALLBACK, "code_verifier": flow["verifier"],
                }).raise_for_status().json()
                keys = client.get(exchange + "/certs").raise_for_status().json()
                subject = verify_id(tokens["id_token"], keys, flow["nonce"],authority)
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, StopIteration, httpx.HTTPError) as exc:
            raise HTTPException(401) from exc
        handle = secrets.token_urlsafe(48)
        with connect(config) as conn:
            conn.execute("DELETE FROM web_sessions WHERE expires_at<=now() OR id=%s",
                         (digest(request.cookies.get("af_session", "")),))
            conn.execute("INSERT INTO web_sessions (id,issuer,subject) VALUES (%s,%s,%s)",
                         (digest(handle), authority, subject))
        response = RedirectResponse(ORIGIN + "/", 303)
        response.delete_cookie("af_flow", path="/api/v1")
        response.headers["Cache-Control"] = "no-store"
        cookie(response, "af_session", handle, 1800)
        return response

    @router.get("/me")
    def me(request: Request) -> Session:
        return current(config, request)

    @router.post("/logout", status_code=204)
    def logout(request: Request) -> Response:
        if request.headers.get("origin") != ORIGIN:
            raise HTTPException(403)
        with connect(config) as conn:
            conn.execute("DELETE FROM web_sessions WHERE id=%s",
                         (digest(request.cookies.get("af_session", "")),))
        response = Response(status_code=204)
        response.delete_cookie("af_session", path="/api/v1")
        return response

    return router
