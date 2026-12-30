"""Redis is a delivery hint. PostgreSQL commits the result and deduplication record."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from redis import Redis
from redis.exceptions import ResponseError
from redis.typing import EncodableT, FieldT

from packages.core.runtime import Settings
from packages.core.tracing import parent, span
from packages.storage.scope import local_scope

GROUP = "workers"


def publish(config: Settings, queue: Redis, after_send: Callable[[], None] | None = None) -> int:
    with local_scope(config) as conn:
        jobs = conn.execute("""
            SELECT tenant_id,run_id,generation,t.traceparent,
              extract(epoch FROM (clock_timestamp()-b.created_at))*1000 AS age
            FROM outbox b LEFT JOIN run_traces t USING(tenant_id,run_id)
            WHERE complete_at IS NULL AND (sent_at IS NULL OR sent_at<now()-interval '60 seconds')
            ORDER BY created_at,run_id LIMIT 16 FOR UPDATE OF b SKIP LOCKED
        """).fetchall()
        for job in jobs:
            channel = f"af:{job['tenant_id']}:runs"
            envelope:dict[FieldT,EncodableT]={"run":str(job["run_id"]),"generation":str(job["generation"])}
            with span("outbox.publish",job["traceparent"],age=float(job["age"]),attempt=job["generation"]),span("queue.send"):
                if context:=parent():
                    envelope["traceparent"]=context
                queue.xadd(channel,envelope)
            if after_send:
                after_send()
            conn.execute(
                """
                UPDATE outbox SET sent_at=now() WHERE tenant_id=%s AND run_id=%s AND generation=%s
            """,
                (job["tenant_id"], job["run_id"], job["generation"]),
            )
        return len(jobs)


def group(queue: Redis, stream: str) -> None:
    try:
        queue.xgroup_create(stream, GROUP, id="0", mkstream=True)
    except ResponseError as exc:
        if not str(exc).startswith("BUSYGROUP"):
            raise


def deliver(
    queue: Redis,
    stream: str,
    entry: str,
    fields: dict[str, str],
    consume: Callable[[UUID, int], bool],
) -> None:
    try:
        run = UUID(fields["run"])
        generation = int(fields["generation"])
        if generation < 1 or generation > 2147483647:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        queue.xadd(stream + ":dead", {"message": entry, "reason": "invalid_envelope"})
    else:
        with span("queue.receive",fields.get("traceparent"),attempt=generation):
            if not consume(run, generation):
                return
    queue.xack(stream, GROUP, entry)


def poll(config: Settings, consumer: str, consume: Callable[[UUID, int], bool]) -> None:
    if not config.redis_url:
        raise RuntimeError("Queue missing")
    with local_scope(config) as conn:
        row = conn.execute("SELECT current_setting('agentforge.tenant_id') AS org").fetchone()
        if not row:
            return
        stream = f"af:{row['org']}:runs"
    with Redis.from_url(
        config.redis_url.get_secret_value(),
        decode_responses=True,
        socket_timeout=3,
        socket_connect_timeout=2,
    ) as queue:
        publish(config, queue)
        group(queue, stream)
        recovered: Any=queue.xautoclaim(stream,GROUP,consumer,30000,"0-0",count=1)
        if recovered[1]:
            for entry,fields in recovered[1]:
                deliver(queue,stream,entry,fields,consume)
            return
        messages: Any = queue.xreadgroup(GROUP, consumer, {stream: ">"}, count=1)
        for _, batch in messages:
            for entry, fields in batch:
                deliver(queue, stream, entry, fields, consume)
