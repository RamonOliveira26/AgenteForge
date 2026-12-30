"""Run the fixed k6 exercise on the unpublished, randomly named Compose lab."""

import argparse
import json
import os
import re
import secrets
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from typing import Any

from load_report import percent, summarize
from tracking import atomic


def require_local(base: str) -> None:
    if os.getenv("AF_PROFILE", "lab") != "lab" or not re.fullmatch(
        r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", base
    ):
        raise ValueError("Fresh local target required")


def verify_load(base: str, get: Callable[[str], Any], run: Callable[..., str], stage: str) -> None:
    require_local(base)
    k6 = os.getenv("AF_K6", "k6")
    release = subprocess.check_output([k6, "version"], text=True).strip()
    if "v2.4.0 " not in release:
        raise ValueError("k6 v2.4.0 expected")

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

    workflow = get("/api/v1/lab")["workflow_version_id"]
    assert sql("SELECT count(*) FROM runs") == "0"
    duration = 45 if stage == "pilot" else 750
    sessions = [secrets.token_urlsafe(48) for _ in range(25)]
    pairs = ",".join(
        f"('load-{i}','{sha256(s.encode()).hexdigest()}')" for i, s in enumerate(sessions)
    )
    sql(f"""
        WITH actors(subject,handle) AS (VALUES {pairs}),
        created AS (INSERT INTO users(issuer,subject)
            SELECT 'http://127.0.0.1:18180/realms/forge',subject FROM actors RETURNING *),
        members AS (INSERT INTO memberships(tenant_id,user_id,roles)
            SELECT o.id,c.id,ARRAY['Operator'] FROM organizations o CROSS JOIN created c WHERE o.name='Aurora')
        INSERT INTO web_sessions(id,issuer,subject)
            SELECT a.handle,c.issuer,c.subject FROM created c JOIN actors a USING(subject);
    """)
    sql("UPDATE scheduling SET concurrency=4 WHERE tenant_id=lab_tenant()")
    run("up", "-d", "--wait", "--scale", "worker=6", "worker")
    assert (
        run(
            "exec",
            "-T",
            "api",
            "python",
            "-c",
            "from packages.core.runtime import Settings;print(Settings().inference)",
        )
        == "simulation"
    )
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output = Path(".agentforge/load") / (stage + "-" + stamp)
    output.mkdir(parents=True)
    stats: list[dict[str, Any]] = []
    with TemporaryDirectory() as folder:
        fixture = Path(folder) / "sessions.json"
        fixture.write_text(
            json.dumps(
                {
                    "sessions": sessions,
                    "workflow": workflow,
                    "url": base,
                    "profile": "lab",
                    "duration": duration,
                }
            )
        )
        raw = Path(folder) / "events.json"
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(("K6_", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"))
        }
        env.update(AF_FIXTURE=fixture.as_posix(), NO_PROXY="127.0.0.1", K6_NO_USAGE_REPORT="true")
        cmd = [
            k6,
            "run",
            "--include-system-env-vars=false",
            "-e",
            "AF_FIXTURE=" + fixture.as_posix(),
            "--quiet",
            "--no-usage-report",
            "--address",
            "",
            "--out",
            "json=" + raw.as_posix(),
            "ops/load/reference.js",
        ]
        start = monotonic()
        with subprocess.Popen(
            cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        ) as load:
            try:
                while load.poll() is None:
                    samples = run("stats", "--no-stream", "--format", "json")
                    rows = (
                        json.loads(samples)
                        if samples.startswith("[")
                        else [json.loads(x) for x in samples.splitlines()]
                    )
                    usage = [
                        {
                            "cpu": row["CPUPerc"],
                            "memory": row["MemUsage"],
                            "name": row.get("Name", ""),
                        }
                        for row in rows
                    ]
                    connections, backlog = sql(
                        "SELECT count(*),(SELECT count(*) FROM runs WHERE state='queued') FROM pg_stat_activity WHERE datname='forge'"
                    ).split("|")
                    stats.append(
                        {
                            "t": round(monotonic() - start, 2),
                            "containers": usage,
                            "connections": int(connections),
                            "queued": int(backlog),
                        }
                    )
                    atomic(output / "resources.json", {"snapshots": stats})
                    print(
                        "k6 lab",
                        stage,
                        stats[-1]["t"],
                        "seconds",
                        connections,
                        "connections",
                        backlog,
                        "queued",
                        flush=True,
                    )
                    if monotonic() - start > duration + 90:
                        raise TimeoutError("Safety limit")
                    try:
                        load.wait(timeout=24)
                    except subprocess.TimeoutExpired:
                        pass
                if load.returncode:
                    error = load.stderr.read().decode(errors="replace") if load.stderr else ""
                    for secret in sessions:
                        error = error.replace(secret, "[private]")
                    raise RuntimeError(error[:900])
            finally:
                if load.poll() is None:
                    load.kill()
        trials = []
        epochs = set()
        with raw.open(encoding="utf8") as stream:
            for line in stream:
                entry = json.loads(line)
                if entry["type"] != "Point" or entry["metric"] != "af_latency":
                    continue
                point = entry["data"]
                tags = point["tags"]
                epochs.add(int(tags["started"]))
                trials.append(
                    {
                        "time": point["time"],
                        "phase": tags["phase"],
                        "ms": point["value"],
                        "route": tags["route"],
                        "ok": tags["ok"] == "true",
                        "status": int(tags["code"]),
                        "finished": tags["finished"],
                    }
                )
    assert len(epochs) == 1 and trials and stats and stats[0]["containers"]
    epoch = epochs.pop()
    atomic(output / "samples.json", {"trials": trials})
    end = monotonic() + 90
    while monotonic() < end and int(
        sql("SELECT count(*) FROM runs WHERE state IN ('queued','running','retry_wait')")
    ):
        sleep(2)
    phase = "pilot" if duration == 45 else "steady"
    # Join the exact admitted cohort without relying on host/container clock agreement.
    completed = json.loads(
        sql(f"""
       WITH expected AS (
         SELECT encode(sha256(convert_to('{phase}-user-'||u||'-pass-'||i,'UTF8')),'hex') AS hash
         FROM generate_series(1,25) u CROSS JOIN generate_series(0,180) i
       )
       SELECT coalesce(json_agg(json_build_object('state',r.state,'ms',1000*extract(epoch FROM r.finished_at-r.created_at),
         'queue_ms',1000*extract(epoch FROM e.occurred_at-r.created_at))), '[]')
       FROM runs r JOIN mutations m ON r.key=m.id::text AND r.tenant_id=m.tenant_id
       JOIN expected x ON m.key_hash=x.hash
       LEFT JOIN events e ON e.tenant_id=r.tenant_id AND e.run_id=r.id AND e.kind='running'
    """)
    )
    atomic(output / "jobs.json", {"jobs": completed})
    times = [x["ms"] for x in completed if x["state"] == "succeeded" and x["ms"] is not None]
    duplicate = int(
        sql(
            "SELECT count(*) FROM (SELECT run_id FROM events WHERE kind='report' GROUP BY run_id HAVING count(*)>1) x"
        )
    )
    report = {
        part: summarize(trials, part)
        for part in (["pilot"] if duration == 45 else ["warmup", "steady", "peak"])
    }
    queue_times = [x["queue_ms"] for x in completed if x["queue_ms"] is not None]
    expected = report[phase]["admit"]["count"] - report[phase]["admit"]["errors"]
    assert expected == len(completed), (expected, len(completed))
    # Capture actual plans after the timed window using the application's RLS role.
    profile = run(
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        Path("scripts/load_plans.py").read_text(encoding="utf8"),
    )
    atomic(output / "plans.json", json.loads(profile))
    proof = {
        "k6": release,
        "stage": stage,
        "workers": 6,
        "tenant_concurrency": 4,
        "users": 25,
        "duration": duration,
        "profile": "lab",
        "provider": "simulation",
        "start_ms": epoch,
        "http": report,
        "jobs": len(completed),
        "succeeded": len(times),
        "duplicates": duplicate,
        "unfinished_at_read": sum(x["phase"] == phase and x["finished"] == "false" for x in trials),
        "p95_queue_ms": percent(queue_times, 0.95),
        "p95_finish_ms": percent(times, 0.95),
        "p99_finish_ms": percent(times, 0.99),
        "max_connections": max(int(r["connections"]) for r in stats),
        "max_backlog": max(int(r["queued"]) for r in stats),
        "samples_sha256": sha256((output / "samples.json").read_bytes()).hexdigest(),
    }
    atomic(output / "result.json", proof)
    print("Results", output, json.dumps(proof))
    assert duplicate == 0 and times
    print("Load accounting, steady window separation and unique report checks passed")


if __name__ == "__main__":
    from check_storage import main

    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["pilot", "before", "after"], default="pilot")
    args = parser.parse_args()
    require_local("http://127.0.0.1:1")
    main(load_stage=args.stage)
