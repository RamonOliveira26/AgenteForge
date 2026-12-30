"""Simulated tickets. The service sees only opaque approval references and digests."""

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval: UUID
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Ticket(BaseModel):
    receipt: UUID
    state: str


def create_app(filename: Path = Path("/tickets/state.db")) -> FastAPI:
    service = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    with closing(sqlite3.connect(filename)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS tickets(
                approval TEXT PRIMARY KEY,digest TEXT NOT NULL,receipt TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS actions(
                receipt TEXT NOT NULL,action TEXT NOT NULL,recorded TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(receipt,action)
            );
        """)

    @service.get("/healthz")
    def health() -> dict[str, bool]:
        return {"ready": True}

    def transition(proof: Proof, operation: str) -> Ticket:
        with closing(sqlite3.connect(filename, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if operation == "create":
                db.execute(
                    "INSERT OR IGNORE INTO tickets VALUES(?,?,?)",
                    (str(proof.approval), proof.digest, str(uuid4())),
                )
            row = db.execute(
                "SELECT digest,receipt FROM tickets WHERE approval=?", (str(proof.approval),)
            ).fetchone()
            if not row:
                raise HTTPException(404)
            if row[0] != proof.digest:
                raise HTTPException(409)
            if operation != "lookup":
                db.execute(
                    "INSERT OR IGNORE INTO actions(receipt,action) VALUES(?,?)", (row[1], operation)
                )
            undone = db.execute(
                "SELECT 1 FROM actions WHERE receipt=? AND action='compensate'", (row[1],)
            ).fetchone()
            return Ticket(receipt=UUID(row[1]), state="compensated" if undone else "created")

    @service.post("/create")
    def create(proof: Proof) -> Ticket:
        return transition(proof, "create")

    @service.post("/lookup")
    def lookup(proof: Proof) -> Ticket:
        return transition(proof, "lookup")

    @service.post("/compensate")
    def compensate(proof: Proof) -> Ticket:
        return transition(proof, "compensate")

    return service
