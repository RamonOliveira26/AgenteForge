"""Claim a generation in a short transaction. No row lock during inference."""
from datetime import UTC, datetime
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

from psycopg.errors import UndefinedTable
from psycopg.types.json import Jsonb
from redis.exceptions import RedisError

from apps.worker.approval import expire, resume_action, wait_for_action
from apps.worker.baseline import investigate
from apps.worker.delivery import poll
from apps.worker.inputs import scoped_inputs
from apps.worker.specialists import collaborate
from packages.core.execution import Payload, compile_plan
from packages.core.graph import Graph, Node
from packages.core.instruments import attempts, execution
from packages.core.investigation import Report, Source
from packages.core.limits import Limits, decide
from packages.core.policy import allowed
from packages.core.runtime import Settings, ready
from packages.core.tracing import span
from packages.models.base import GenerationError
from packages.storage.capacity import turn
from packages.storage.checkpoints import checkpoint_scope
from packages.storage.controls import awaken, limits_for
from packages.storage.leases import LostLease, acquire, heartbeat
from packages.storage.scope import local_scope
from packages.storage.usage import Connection

CONSUMER=uuid4().hex


def event(conn: Connection,key: tuple[UUID,UUID],kind: str,payload: dict[str,Any]|None=None) -> None:
    conn.execute("""
        INSERT INTO events (tenant_id,run_id,sequence,kind,payload)
        SELECT %s,%s,coalesce(max(sequence),0)+1,%s,%s FROM events WHERE tenant_id=%s AND run_id=%s
    """,(*key,kind,Jsonb(payload or {}),*key))


def complete(conn: Connection,key: tuple[UUID,UUID],generation: int) -> None:
    conn.execute("""
        UPDATE outbox SET complete_at=clock_timestamp() WHERE tenant_id=%s AND run_id=%s AND generation=%s
    """,(*key,generation))


def defer_until_slot(conn: Connection, key: tuple[UUID, UUID], generation: int) -> bool:
    result = conn.execute(
        """
        UPDATE outbox SET sent_at=NULL
        WHERE tenant_id=%s AND run_id=%s AND generation=%s AND complete_at IS NULL
        """,
        (*key, generation),
    )
    return result.rowcount == 1


def permitted(conn: Connection,run: dict[str,Any]) -> bool:
    membership = conn.execute("""
        SELECT m.roles FROM memberships m JOIN users u ON u.id=m.user_id
        JOIN organizations o ON o.id=m.tenant_id
        WHERE m.tenant_id=%s AND m.user_id=%s AND m.status='active'
        AND u.status='active' AND o.status='active'
    """, (run["tenant_id"], run["requested_by"])).fetchone()
    return bool(membership and allowed(membership["roles"], "execute", active=True))


@span("graph.execute")
def execute_plan(conn: Connection,config: Settings,run: dict[str,Any]) -> Report:
    key=(run["tenant_id"],run["id"])
    pinned=conn.execute("""
        SELECT version_id FROM run_agents a WHERE run_id=%s AND NOT EXISTS
        (SELECT 1 FROM disabled_versions d WHERE d.version_id=a.version_id)
    """,(run["id"],)).fetchone()
    if not pinned:
        raise GenerationError("policy")
    scoped_inputs(conn,run)
    if run["strategy"]=="multi":
        return collaborate(conn,config,run,pinned["version_id"])
    node=Node(name="investigator",version=pinned["version_id"],kind="agent",
              inputs="evidence",outputs="diagnosis")
    graph=Graph(nodes=(node,),edges=(),entry=node.name,finish=node.name)

    def execute(task: Node,values: list[Payload],iteration: int) -> Payload:
        outcome=investigate(conn,config,*key,[Source(**s) for s in values[0]["sources"]])
        return outcome.model_dump()

    with checkpoint_scope(config,*key,lease=run["lease"]) as (saver,params):
        state=compile_plan(graph,execute,saver=saver,params=params)({"sources":run["sources"]})
    return Report.model_validate(state["steps"][node.name]["output"])


@span("worker.attempt")
def consume(config: Settings,run_id: UUID,generation: int) -> bool:
    with local_scope(config) as conn:
        run=conn.execute("""
            SELECT r.id,r.tenant_id,r.state,r.strategy,r.requested_by,r.incident_id,r.workflow_version_id,r.request_ticket,i.sources,c.deadline FROM runs r
            JOIN incidents i USING (tenant_id,incident_id)
            JOIN run_controls c ON c.tenant_id=r.tenant_id AND c.run_id=r.id
            JOIN outbox b ON b.run_id=r.id AND b.tenant_id=r.tenant_id
            WHERE r.id=%s AND b.generation=%s AND b.complete_at IS NULL
            AND ((r.state='queued' AND r.version=b.generation)
                OR (r.state='running' AND r.version=b.generation+1))
            FOR NO KEY UPDATE OF r
        """,(run_id,generation)).fetchone()
        if not run:
            return True
        key=(run["tenant_id"],run_id)
        if run["state"]=="queued":
            free=conn.execute("SELECT slot_available(%s) AS free",(config.inference,)).fetchone()
            if not free:
                return False
            if not free["free"]:
                # Capacity is temporary. Commit a fresh delivery hint before ACK
                # instead of waiting for the crash-recovery idle timeout.
                return defer_until_slot(conn, key, generation)
        lease=acquire(conn,run_id,UUID(CONSUMER))
        if not lease:
            expired=conn.execute("""
                UPDATE runs SET state='failed',version=version+1 WHERE tenant_id=%s AND id=%s
                  AND EXISTS(SELECT 1 FROM worker_leases WHERE run_id=%s AND attempts>=5
                             AND expires_at<=clock_timestamp()) RETURNING tenant_id
            """,(*key,run_id)).fetchone()
            if expired:
                event(conn,key,"attempts_exhausted")
                complete(conn,key,generation)
            return bool(expired)
        attempts.inc()
        started=monotonic()
        run["lease"]=lease
        if run["deadline"]<=datetime.now(UTC):
            conn.execute("UPDATE runs SET state='expired',version=version+1 WHERE tenant_id=%s AND id=%s",key)
            event(conn,key,"expired")
            complete(conn,key,generation)
            lease.finish(conn)
            return True
        if not permitted(conn,run) or (config.external and (run.get("request_ticket") or run["strategy"] != "single")):
            conn.execute("""
                UPDATE runs SET state='cancelled',version=version+1 WHERE tenant_id=%s AND id=%s
            """,key)
            event(conn,key,"permission_revoked")
            complete(conn,key,generation)
            lease.finish(conn)
            return True
        if run["state"]=="queued":
            conn.execute("""
                UPDATE runs SET state='running',version=version+1 WHERE tenant_id=%s AND id=%s
            """,key)
            event(conn,key,"running")

    with heartbeat(config,lease),local_scope(config) as conn:
        state="succeeded"
        wake=None
        report=None
        try:
            limits_for(conn,key)
            report=None if config.external else resume_action(conn,config,run)
            if report is None:
                report=execute_plan(conn,config,run)
                if not config.external and wait_for_action(conn,config,run,report):
                    report=None
                    state="waiting_approval"
        except GenerationError as exc:
            transition=decide(Limits(run["deadline"]),datetime.now(UTC),exc.kind,lease.fence)
            state=transition.state
            wake=transition.wake
        except ValueError:
            state="failed"
        if datetime.now(UTC)>=run["deadline"]:
            report=None
            state="expired"
        if not permitted(conn,run):
            report=None
            state="cancelled"
        if not conn.execute("""
            UPDATE runs SET state=%s,version=version+1
            WHERE tenant_id=%s AND id=%s AND state='running' AND version=%s
        """,(state,*key,generation+1)).rowcount:
            raise LostLease
        if state=="retry_wait":
            conn.execute("UPDATE run_controls SET wake_at=%s WHERE tenant_id=%s AND run_id=%s",(wake,*key))
        if report:
            event(conn,key,"report",report.model_dump())
        event(conn,key,state)
        complete(conn,key,generation)
        lease.finish(conn)
    execution.labels(state).observe(monotonic()-started)
    return True


def tick(config: Settings) -> bool:
    if not ready(config):
        return False
    if config.operational:
        try:
            with turn(config):
                expire(config)
                awaken(config)
                poll(config,CONSUMER,lambda job,seq: consume(config,job,seq))
        except LostLease:
            return True
        except (UndefinedTable,RedisError):
            return False
    return True
