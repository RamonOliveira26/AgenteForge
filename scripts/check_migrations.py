"""Migrate empty storage and exercise the previous API on expanded storage."""

import json
import secrets
import subprocess
import tarfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory


def previous(folder: Path) -> str:
    ref = subprocess.check_output(
        ["git", "log", "-1", "--format=%H", "--grep=^AgentForge-Step: 073$"], text=True
    ).strip()
    if not ref:
        raise RuntimeError("Fetch history through step 073")
    stream = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=tar",
            ref,
            "apps/api",
            "apps/worker",
            "packages",
            "examples",
            "alembic.ini",
            "uv.lock",
        ]
    )
    with tarfile.open(fileobj=BytesIO(stream)) as archive:
        archive.extractall(folder, filter="data")
    if (folder / "uv.lock").read_bytes().replace(b"\r\n", b"\n") != Path(
        "uv.lock"
    ).read_bytes().replace(b"\r\n", b"\n"):
        raise RuntimeError("Build the older dependency layer before comparing")
    return ref


def exercise(run: Callable[..., str], account: str) -> None:
    def sql(statement: str) -> str:
        return run(
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "forge",
            "-XAtq",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            statement,
        )

    with TemporaryDirectory() as folder:
        tree = Path(folder)
        tree.chmod(0o755)
        ref = previous(tree)

        def old(service: str, *args: str) -> str:
            return run(
                "run",
                "--no-deps",
                "--rm",
                "-T",
                "-v",
                tree.as_posix() + ":/previous:ro",
                "-w",
                "/previous",
                service,
                *args,
            )

        assert sql("SELECT to_regclass('public.runs') IS NULL") == "t"
        old("migrate", "python", "-m", "packages.storage.bootstrap")
        assert sql("SELECT version_num FROM alembic_version") == "0031"
        old_count = sql("SELECT count(*) FROM users")
        marker = sql("SELECT id FROM workflow_versions LIMIT 1")
        assert marker and int(old_count) > 0
        # This is a disposable database built from a clean, preceding release tree.
        run("exec", "-T", "db", "pg_dump", "-U", "forge", "-Fc", "-f", "/tmp/before.dump", "forge")
        run("exec", "-T", "db", "pg_restore", "--list", "/tmp/before.dump")
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(run, "run", "--rm", "-T", "--no-deps", "migrate") for _ in range(2)]
            for job in jobs:
                assert "Aurora" in job.result(timeout=180)
        assert sql("SELECT count(*) FROM users") == old_count
        assert sql("SELECT version_num FROM alembic_version") >= "0032"
        assert (
            sql(
                "SELECT count(*) FROM information_schema.columns WHERE table_name='runs' AND column_name='finished_at'"
            )
            == "1"
        )
        handle = secrets.token_urlsafe(48)
        digest = sha256(handle.encode()).hexdigest()
        sql(
            f"INSERT INTO web_sessions(id,issuer,subject) VALUES ('{digest}','http://127.0.0.1:18180/realms/forge','{account}')"
        )
        answer = old(
            "api",
            "python",
            "-c",
            """
import json,sys
from pathlib import Path
from apps.api import main
from fastapi.testclient import TestClient
assert Path(main.__file__).is_relative_to("/previous")
with TestClient(main.create_app(),base_url="http://127.0.0.1:8100") as c:
    c.cookies.set("af_session",sys.argv[1])
    result=c.get("/api/v1/lab")
    assert result.status_code==200,result.status_code
    print(json.dumps(result.json()))
""",
            handle,
        )
        data = json.loads(answer.splitlines()[-1])
        assert data["workflow_version_id"] == marker and len(data["incidents"]) == 3
        print("Empty DB, previous snapshot, concurrent upgrade and old API passed", ref)


if __name__ == "__main__":
    from check_storage import main

    main(migrations=True)
