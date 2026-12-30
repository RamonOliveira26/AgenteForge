import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from apps.tickets.main import create_app


def test_lost_response(tmp_path: Path) -> None:
    db = tmp_path / "simulation.db"
    args = {"approval": str(uuid4()), "digest": "1" * 64}
    with TestClient(create_app(db)) as client:
        assert client.post("/lookup", json=args).status_code == 404
        client.post("/create", json=args)
    with TestClient(create_app(db)) as client:
        receipt = client.post("/lookup", json=args).json()
        assert receipt["state"] == "created"
        assert client.post("/create", json=args).json() == receipt
        assert client.post("/create", json={**args, "digest": "2" * 64}).status_code == 409
        for _ in range(2):
            assert client.post("/compensate", json=args).json() == {
                **receipt,
                "state": "compensated",
            }
        assert client.post("/create", json=args).json()["state"] == "compensated"
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT count(*) FROM tickets").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM actions").fetchone() == (2,)
