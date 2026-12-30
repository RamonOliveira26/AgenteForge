"""Pull lab totals on the worker target. Count each persistent event once."""

from collections.abc import Iterator

from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily, Metric

from packages.core.runtime import Settings
from packages.storage.scope import local_scope


class Ledger:
    def collect(self) -> Iterator[Metric]:
        with local_scope(Settings()) as conn:
            conn.execute("SET LOCAL statement_timeout='1500ms'")
            row = conn.execute("""
                SELECT count(*) FILTER(WHERE state IN ('queued','retry_wait')) AS queued,
                  count(*) FILTER(WHERE state='waiting_approval') AS waiting,
                  count(*) FILTER(WHERE state='running') AS active,
                  coalesce(max(extract(epoch FROM now()-created_at)) FILTER(WHERE state='queued'),0) AS age
                FROM runs
            """).fetchone()
            if not row:
                return
            utilization=conn.execute("""
                SELECT coalesce(sum(quantity),0)::float / token_limit AS ratio FROM budgets b
                LEFT JOIN usage_entries u ON u.tenant_id=b.tenant_id AND u.kind IN ('input','output')
                  AND u.created_at>=date_trunc('day',now(),'UTC')
                GROUP BY b.token_limit
            """).fetchone()
            terminal = conn.execute("""SELECT state,count(*) AS n FROM runs
              WHERE state IN ('succeeded','failed','expired','cancelled') GROUP BY state""").fetchall()
            spend = conn.execute("""
                SELECT measurement,sum(quantity) AS tokens,
                    sum(amount) FILTER(WHERE measurement='measured' AND currency='USD') AS usd
                FROM usage_entries WHERE kind IN ('input','output') AND measurement IN ('measured','estimated')
                GROUP BY measurement
            """).fetchall()
            reports = conn.execute("""
                SELECT count(*) AS n FROM events WHERE kind='report' AND payload->>'finding'='insufficient_evidence'
            """).fetchone()
            wait = conn.execute("""
                WITH spans AS (
                    SELECT kind,occurred_at,lead(occurred_at) OVER(PARTITION BY run_id ORDER BY sequence) AS following
                    FROM events
                )
                SELECT sum(extract(epoch FROM following-occurred_at)) AS seconds FROM spans WHERE kind='waiting_approval'
            """).fetchone()
        for column, name in (
            ("queued", "queue_depth"),
            ("waiting", "human_waiting"),
            ("active", "active_workers"),
            ("age", "oldest_queued_seconds"),
        ):
            yield GaugeMetricFamily("af_" + name, "Lab snapshot " + name, value=float(row[column]))
        finished = CounterMetricFamily("af_finished", "Runs by terminal state", labels=["state"])
        for item in terminal:
            finished.add_metric([item["state"]], item["n"])
        yield finished
        if utilization:
            yield GaugeMetricFamily("af_token_utilization_ratio","Daily lab token ratio",value=utilization["ratio"])
        tokens = CounterMetricFamily("af_tokens", "Tokens from ledger", labels=["measurement"])
        for item in spend:
            tokens.add_metric([item["measurement"]], float(item["tokens"]))
            if item["usd"] is not None:
                yield CounterMetricFamily(
                    "af_measured_usd", "Measured USD with price entries", value=float(item["usd"])
                )
        yield tokens
        if reports:
            yield CounterMetricFamily("af_abstentions", "Abstaining reports", value=reports["n"])
        if wait and wait["seconds"] is not None:
            yield CounterMetricFamily(
                "af_human_wait_seconds", "Completed approval waits", value=float(wait["seconds"])
            )
