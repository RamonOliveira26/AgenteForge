"""Transactional mutation claims. Keep secrets out of stored responses."""
import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from packages.core.policy import Actor


@dataclass(frozen=True)
class Claim:
    id: UUID
    digest: str
    cached: dict[str, Any] | None

    def finish(self, conn: psycopg.Connection[dict[str, Any]], data: dict[str, Any]) -> None:
        updated = conn.execute("""
            UPDATE mutations SET response=%s WHERE id=%s AND response IS NULL
        """, (Jsonb(data),self.id))
        if updated.rowcount != 1:
            raise RuntimeError("Lost mutation claim")


def claim(conn: psycopg.Connection[dict[str, Any]], actor: Actor, operation: str,
          key: str, body: BaseModel) -> Claim:
    canonical = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    scope = (actor.tenant_id, actor.user_id, operation, hashlib.sha256(key.encode()).hexdigest())
    row = conn.execute("""
        INSERT INTO mutations(tenant_id,actor,operation,key_hash,body_hash)
        VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (tenant_id,actor,operation,key_hash) DO UPDATE
        SET id=gen_random_uuid(), body_hash=excluded.body_hash, expires_at=excluded.expires_at,
            response=NULL WHERE mutations.expires_at<=now()
        RETURNING id
    """, (*scope,digest)).fetchone()
    if row:
        return Claim(row["id"],digest,None)
    prior = conn.execute("""
        SELECT id,body_hash,response FROM mutations WHERE tenant_id=%s AND actor=%s
        AND operation=%s AND key_hash=%s FOR UPDATE
    """,scope).fetchone()
    if not prior or prior["body_hash"] != digest or not prior["response"]:
        raise HTTPException(409)
    return Claim(prior["id"],digest,prior["response"])
