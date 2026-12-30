import sys
from uuid import UUID

import httpx

from packages.core.runtime import Settings
from packages.storage.scope import local_scope
from packages.tools.readers import read


def main() -> None:
    config = Settings()
    workflow = UUID(sys.argv[1])
    raw = b'{"incident_id":"INC-001","start":"2026-04-01T08:00:00Z","end":"2026-04-01T10:00:00Z"}'
    scope = {"evidence:read"}
    # Check HTTP dispatch from the API network before opening a tenant transaction.
    # The Compose probe checks only a TCP listener inside the reader container.
    with httpx.Client(trust_env=False, timeout=5, follow_redirects=False) as client:
        invalid = client.post("http://readers:8120/read", json={})
        assert invalid.status_code == 422, invalid.status_code
    with local_scope(config) as conn:
        row = conn.execute("SELECT lab_tenant() AS org").fetchone()
        assert row
        org = row["org"]
        result = read(conn, org, workflow, "logs", raw, user=scope, org=scope, agent=scope)
        assert [e.source.id for e in result.items] == ["log-042"]
        conn.execute("INSERT INTO revoked_sources VALUES (%s,'INC-001','log-042',now())", (org,))
        assert not read(conn, org, workflow, "logs", raw, user=scope, org=scope, agent=scope).items
        try:
            read(conn, UUID(sys.argv[2]), workflow, "logs", raw, user=scope, org=scope, agent=scope)
        except PermissionError:
            pass
        else:
            raise AssertionError("Cross-tenant read")


if __name__ == "__main__":
    main()
