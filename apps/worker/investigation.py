"""Lab only. One transaction owns selection, decisions and completion."""
from uuid import UUID, uuid4

from psycopg.errors import UndefinedTable
from psycopg.types.json import Jsonb
from redis.exceptions import RedisError

from apps.worker.baseline import investigate
from apps.worker.delivery import poll
from packages.core.execution import Payload, compile_plan
from packages.core.graph import Graph, Node
from packages.core.investigation import Report, Source
from packages.core.policy import allowed
from packages.core.runtime import Settings, ready
from packages.models.base import GenerationError
from packages.storage.checkpoints import checkpoint_scope
from packages.storage.scope import local_scope

CONSUMER=uuid4().hex


def consume(config: Settings,run_id: UUID,generation: int) -> bool:
    with local_scope(config) as conn:
        run = conn.execute("""
            SELECT r.id, r.tenant_id, r.requested_by, i.sources FROM runs r
            JOIN incidents i USING (tenant_id, incident_id)
            JOIN organizations o ON o.id=r.tenant_id
            JOIN outbox b ON b.run_id=r.id AND b.tenant_id=r.tenant_id
            WHERE r.state='queued' AND r.id=%s AND r.version=%s
            AND b.generation=r.version AND b.complete_at IS NULL
            FOR NO KEY UPDATE OF r
        """,(run_id,generation)).fetchone()
        if not run:
            return True
        conn.execute("UPDATE outbox SET complete_at=now() WHERE run_id=%s AND generation=%s",
                     (run_id,generation))
        key = (run["tenant_id"], run["id"])
        membership = conn.execute("""
            SELECT m.roles FROM memberships m JOIN users u ON u.id=m.user_id
            JOIN organizations o ON o.id=m.tenant_id
            WHERE m.tenant_id=%s AND m.user_id=%s AND m.status='active'
            AND u.status='active' AND o.status='active'
        """, (run["tenant_id"], run["requested_by"])).fetchone()
        if not membership or not allowed(membership["roles"], "execute", active=True):
            conn.execute("""
                UPDATE runs SET state='cancelled',version=version+1 WHERE tenant_id=%s AND id=%s
            """, key)
            conn.execute("""
                INSERT INTO events (tenant_id,run_id,sequence,kind)
                VALUES (%s,%s,2,'permission_revoked')
            """, key)
            return True
        conn.execute("""
            UPDATE runs SET state='running',version=version+1 WHERE tenant_id=%s AND id=%s
        """, key)
        conn.execute("""
            INSERT INTO events (tenant_id,run_id,sequence,kind) VALUES (%s,%s,2,'running')
        """, key)
        try:
            pinned=conn.execute("""
                SELECT version_id FROM run_agents a WHERE run_id=%s AND NOT EXISTS
                (SELECT 1 FROM disabled_versions d WHERE d.version_id=a.version_id)
            """,(run["id"],)).fetchone()
            if not pinned:
                raise GenerationError("policy")
            node=Node(name="investigator",version=pinned["version_id"],kind="agent",
                      inputs="evidence",outputs="diagnosis")
            graph=Graph(nodes=(node,),edges=(),entry=node.name,finish=node.name)

            def execute(task: Node,values: list[Payload],iteration: int) -> Payload:
                outcome=investigate(conn,config,*key,[Source(**s) for s in values[0]["sources"]])
                return outcome.model_dump()

            with checkpoint_scope(config,*key) as (saver,params):
                state=compile_plan(graph,execute,saver=saver,params=params)({"sources":run["sources"]})
            report=Report.model_validate(state["steps"][node.name]["output"])
        except (GenerationError, ValueError):
            conn.execute("UPDATE runs SET state='failed',version=version+1 WHERE tenant_id=%s AND id=%s",key)
            conn.execute("INSERT INTO events (tenant_id,run_id,sequence,kind) VALUES (%s,%s,3,'failed')",key)
            return True
        conn.execute("""
            INSERT INTO events (tenant_id,run_id,sequence,kind,payload)
            VALUES (%s,%s,3,'report',%s),(%s,%s,4,'succeeded','{}')
        """, (*key, Jsonb(report.model_dump()), *key))
        conn.execute("""
            UPDATE runs SET state='succeeded',version=version+1 WHERE tenant_id=%s AND id=%s
        """, key)
        return True


def tick(config: Settings) -> bool:
    if not ready(config):
        return False
    if config.profile == "lab" and config.local_demo:
        try:
            poll(config,CONSUMER,lambda job,seq: consume(config,job,seq))
        except (UndefinedTable,RedisError):
            return False
    return True
