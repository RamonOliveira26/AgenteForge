"""Exercise an upgrade from revision 0001 with an existing event in a fresh cluster."""
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from lab import setup


def main() -> None:
    with TemporaryDirectory() as temp:
        env = Path(temp) / "lab.env"
        setup(env)
        project = "af-upgrade-" + secrets.token_hex(6)

        def run(*args: str) -> str:
            clean = {k: v for k, v in os.environ.items()
                     if k not in {"APP_PASSWORD", "QUEUE_PASSWORD", "DB_PASSWORD"}}
            result = subprocess.run(["docker", "compose", "-p", project, "-f", "compose.yaml",
                                     "--env-file", str(env), *args], env=clean,
                                    text=True, stdout=subprocess.PIPE, check=True)
            return result.stdout.strip()

        def sql(query: str) -> str:
            return run("exec", "-T", "db", "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
                       "-U", "forge", "-c", query)

        try:
            run("build", "api")
            run("up", "-d", "--wait", "db", "queue")
            run("run", "--rm", "migrate", "alembic", "upgrade", "0001")
            run("run", "--rm", "migrate", "python", "-m", "packages.storage.lab")
            sql("""
                INSERT INTO runs(tenant_id,workflow_version_id,incident_id,strategy,key,body_hash)
                SELECT tenant_id,id,'INC-001','single','before','fixture' FROM workflow_versions;
                INSERT INTO events(tenant_id,run_id,sequence,kind)
                SELECT tenant_id,id,1,'queued' FROM runs;
            """)
            before = sql("SELECT row_to_json(e)::text FROM events e")
            run("run", "--rm", "migrate")
            assert before and sql("SELECT row_to_json(e)::text FROM events e") == before
            assert sql("SELECT count(*) FROM memberships") == "3"
            assert sql("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname='forge_app'") == "f"
            sql("""
                DO $$
                DECLARE
                    a uuid := (SELECT id FROM organizations WHERE name='Aurora');
                    b uuid := (SELECT id FROM organizations WHERE name='Boreal');
                    g uuid;
                BEGIN
                    BEGIN
                        INSERT INTO memberships SELECT * FROM memberships;
                        RAISE EXCEPTION 'duplicate accepted';
                    EXCEPTION WHEN unique_violation THEN NULL;
                    END;
                    INSERT INTO groups (tenant_id,name) VALUES (a,'test') RETURNING id INTO g;
                    BEGIN
                        INSERT INTO group_members SELECT b,g,user_id FROM memberships WHERE tenant_id=b;
                        RAISE EXCEPTION 'cross reference accepted';
                    EXCEPTION WHEN foreign_key_violation THEN NULL;
                    END;
                    BEGIN
                        DELETE FROM memberships WHERE tenant_id=b;
                        RAISE EXCEPTION 'last administrator removed';
                    EXCEPTION WHEN check_violation THEN NULL;
                    END;
                    BEGIN
                        UPDATE memberships SET roles=ARRAY['Viewer'] WHERE tenant_id=a;
                        RAISE EXCEPTION 'last administrator demoted';
                    EXCEPTION WHEN check_violation THEN NULL;
                    END;
                    BEGIN
                        DELETE FROM memberships WHERE tenant_id=a AND user_id IN
                            (SELECT owner FROM agents WHERE tenant_id=a);
                        RAISE EXCEPTION 'referenced agent owner deleted';
                    EXCEPTION WHEN foreign_key_violation THEN NULL;
                    END;
                    BEGIN
                        UPDATE users SET status='disabled' WHERE id IN
                            (SELECT user_id FROM memberships WHERE tenant_id=a);
                        RAISE EXCEPTION 'last administrator disabled';
                    EXCEPTION WHEN check_violation THEN NULL;
                    END;
                END $$;
            """)
            print("Upgrade, preserved event, admin, duplicate and cross-tenant checks passed")
        finally:
            run("down", "--volumes")


if __name__ == "__main__":
    main()
