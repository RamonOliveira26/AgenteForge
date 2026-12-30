"""Smoke the four read-only images in a private, synthetic Compose network."""

import json
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.request import urlopen

from build_images import VERSION, build, docker
from lab import setup
from tracking import atomic


def verify(assets: dict[str, Any]) -> None:
    project = "af-images-" + secrets.token_hex(5)
    with TemporaryDirectory() as tmp:
        credentials = Path(tmp) / "lab.env"
        setup(credentials)
        services: dict[str, Any] = {
            role: {"image": entry["image"]} for role, entry in assets.items()
        }
        fixture = Path("examples/incidents").resolve().as_posix()
        for service in ("migrate", "api"):
            services[service]["volumes"] = [
                {
                    "type": "bind",
                    "source": fixture,
                    "target": "/srv/examples/incidents",
                    "read_only": True,
                }
            ]
        services["web"].update(
            read_only=True,
            cap_drop=["ALL"],
            tmpfs=["/tmp"],
            ports=["127.0.0.1::8080"],
            security_opt=["no-new-privileges:true"],
            networks=["edge"],
        )
        cfg = Path(tmp) / "override.json"
        cfg.write_text(json.dumps({"services": services}))
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in {"DB_PASSWORD", "QUEUE_PASSWORD", "APP_PASSWORD"}
        }
        env.update(LAB_API_PORT="0")

        def run(*args: str) -> str:
            return subprocess.check_output(
                [
                    "docker",
                    "compose",
                    "--env-file",
                    str(credentials),
                    "-p",
                    project,
                    "-f",
                    "compose.yaml",
                    "-f",
                    str(cfg),
                    *args,
                ],
                text=True,
                env=env,
                timeout=240,
            ).strip()

        try:
            run("up", "--no-build", "-d", "--wait", "db", "queue")
            run("run", "--no-deps", "--rm", "-T", "migrate")
            run("up", "--no-build", "-d", "--wait", "--wait-timeout", "120", "api", "worker", "web")
            for role in ("api", "worker", "web"):
                cid = run("ps", "-q", role)
                item = json.loads(docker("inspect", cid))[0]
                assert item["Image"] == assets[role]["id"] and item["HostConfig"]["ReadonlyRootfs"]
                assert item["Config"]["User"] == "65532:65532"
                if role == "worker":
                    continue
                base = "http://" + run("port", role, "8100" if role == "api" else "8080")
                assert base.startswith("http://127.0.0.1:")
                for route in (
                    "/healthz",
                    "/readyz",
                    "/version",
                    "/" if role == "web" else "/openapi.json",
                ):
                    with urlopen(base + route, timeout=10) as resp:
                        assert resp.status == 200
                        if route == "/version":
                            identity = json.load(resp)
                            assert identity["version"] == VERSION
                            assert (
                                identity.get("revision")
                                or resp.headers.get("X-AgentForge-Revision")
                            ) == assets[role]["revision"]
                        if route == "/":
                            assert b"/assets/" in resp.read()
            run("stop", "-t", "35", "api", "worker", "web")
            for role in ("worker", "api", "web"):
                cid = run("ps", "-a", "-q", role)
                state = json.loads(docker("inspect", cid))[0]["State"]
                assert state["ExitCode"] in (0, 143) and not state["OOMKilled"], (
                    role,
                    state["ExitCode"],
                )
            atomic(Path(".agentforge/images/verified.json"), assets)
            print(
                "Layer inventory, restricted users, migration, health, revision and graceful stop passed"
            )
        finally:
            run("down", "-v", "--remove-orphans")


if __name__ == "__main__":
    verify(build())
