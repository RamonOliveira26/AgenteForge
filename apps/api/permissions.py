from typing import Any

import psycopg
from fastapi import HTTPException, Request

from apps.api.auth import digest
from apps.api.auth import issuer as authority
from apps.api.guard import limit
from packages.core.policy import Actor, allowed
from packages.core.runtime import Settings
from packages.storage.scope import bind


def authorize(conn: psycopg.Connection[dict[str, Any]], config: Settings, request: Request,
              action: str) -> Actor:
    conn.execute("SELECT set_config('agentforge.correlation_id',%s,true)", (request.state.correlation,))
    issuer = authority(config)
    if config.identity:
        row = conn.execute("""
            SELECT subject FROM web_sessions WHERE issuer=%s AND id=%s AND expires_at>now()
        """, (issuer, digest(request.cookies.get("af_session", "")))).fetchone()
        if not row:
            raise HTTPException(401)
        subject = row["subject"]
        tenant = conn.execute("SELECT id FROM my_tenants(%s) LIMIT 1",
                              (digest(request.cookies.get("af_session","")),)).fetchone()
        if not tenant:
            raise HTTPException(403)
        bind(conn,tenant["id"])
    else:
        raise HTTPException(401)
    membership = conn.execute("""
        SELECT m.user_id, m.tenant_id, m.roles FROM memberships m
        JOIN users u ON u.id=m.user_id JOIN organizations o ON o.id=m.tenant_id
        WHERE u.issuer=%s AND u.subject=%s
        AND m.status='active' AND u.status='active' AND o.status='active'
    """, (issuer, subject)).fetchone()
    if not membership or not allowed(membership["roles"], action, active=True):
        raise HTTPException(403)
    actor = Actor(membership["tenant_id"],membership["user_id"],tuple(membership["roles"]))
    if not getattr(request.state,"quota_checked",False):
        limit(config,actor,request.method not in ("GET","HEAD"))
        request.state.quota_checked=True
    return actor
