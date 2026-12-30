"""Capture read-only query plans from a warm, synthetic database with RLS enabled."""

import ast
import inspect
import json
from typing import Any

from packages.core.runtime import Settings
from packages.storage.capacity import measure
from packages.storage.scope import local_scope


def work() -> dict[str, Any]:
    result = {}
    config = Settings()
    with local_scope(config) as conn:
        current = conn.execute("SELECT lab_tenant() AS t,current_user AS role").fetchone()
        assert current and current["role"] == "forge_app"
        org = current["t"]
        statement = next(
            n.value
            for n in ast.walk(ast.parse(inspect.getsource(measure)))
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and " AS pending" in n.value
        )
        queries = {
            "capacity": statement,
            "spend": "SELECT sum(quantity) FROM usage_entries WHERE tenant_id=%s AND kind IN ('input','output') AND created_at>=date_trunc('day',now(),'UTC')",
            "pending": "SELECT count(*) FROM runs WHERE tenant_id=%s AND state IN ('queued','running','retry_wait')",
        }
        for name, query in queries.items():
            assert query.strip().startswith("SELECT")
            row = conn.execute(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + query, (org,) * query.count("%s")
            ).fetchone()
            assert row
            result[name] = row["QUERY PLAN"][0]
    return result


if __name__ == "__main__":
    print(json.dumps(work()))
