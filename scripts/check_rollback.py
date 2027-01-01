"""Observe containment and recovery through Traefik using a disposable lab CA."""

import hashlib
import json
import secrets
import socket
import ssl
from http.client import HTTPResponse
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from uuid import UUID

from check_edge import HOST, cert, forward, renew
from check_promotion import route
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from kube_lab import Lab, database
from promotion import ROUTE, active, cutover, exclusive, switch
from rollback import MAINTENANCE, reverse
from rollout_lab import apply_candidate, inspect_pods, references, workspace
from tracking import atomic

BLUE, GREEN = "forge-blue", "forge-green"


def maintenance(lab: Lab, image: str) -> None:
    labels = {"app": "af-maintenance"}
    lab.apply(
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": "maintenance", "labels": labels},
            "spec": {
                "automountServiceAccountToken": False,
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": 65532,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "containers": [
                    {
                        "name": "pause",
                        "image": image,
                        "imagePullPolicy": "Never",
                        "securityContext": {
                            "allowPrivilegeEscalation": False,
                            "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]},
                        },
                        "command": [
                            "python",
                            "-c",
                            """
from http.server import BaseHTTPRequestHandler,HTTPServer
class Down(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(503)
        self.send_header('X-AgentForge-State','maintenance')
        self.end_headers()
    do_POST=do_GET
HTTPServer(('0.0.0.0',8080),Down).serve_forever()
""",
                        ],
                    }
                ],
            },
        },
        *[
            {
                "apiVersion": "v1",
                "kind": "Service",
                "metadata": {"name": "maintenance-" + component},
                "spec": {
                    "selector": labels,
                    "ports": [{"name": "http", "port": 8080, "targetPort": 8080}],
                },
            }
            for component in ("api", "web")
        ],
    )
    lab.kubectl("wait", "--for=condition=Ready", "pod/maintenance", "--timeout=120s")


def exercise(lab: Lab, m: dict[str, Any], chart: Path, *, promote_again: bool = False) -> None:
    k = lab.kubectl
    database(lab)
    issuer = Ed25519PrivateKey.generate()
    trust = ssl.create_default_context(
        cadata=cert(issuer, issuer, True).public_bytes(serialization.Encoding.PEM).decode()
    )
    renew(lab, issuer)
    images = references(m)
    maintenance(lab, images["api"])
    apply_candidate(lab, m, chart, "forge", release=BLUE, edge=True)
    route(lab, "forge", BLUE)
    k(
        "patch",
        "ingress",
        ROUTE,
        "--type=merge",
        "-p",
        json.dumps(
            {
                "spec": {"tls": [{"hosts": [HOST], "secretName": "af-ingress"}]},
                "metadata": {
                    "annotations": {
                        "traefik.ingress.kubernetes.io/router.entrypoints": "websecure",
                        "traefik.ingress.kubernetes.io/router.tls": "true",
                    }
                },
            }
        ),
    )

    def sql(statement: str) -> str:
        return k(
            "exec",
            "-i",
            "db",
            "--",
            "psql",
            "-U",
            "forge",
            "-XAtq",
            "-v",
            "ON_ERROR_STOP=1",
            data=statement,
        )

    schema = sql("SELECT version_num FROM alembic_version;")
    base = {"schema": schema, "supported": ["0033"], "images": images, "stable_images": images}
    handle = secrets.token_urlsafe(48)
    digest = hashlib.sha256(handle.encode()).hexdigest()
    identity = "http://127.0.0.1:18180/realms/forge"
    sql(f"""
        BEGIN;
        INSERT INTO users(issuer,subject) VALUES ('{identity}','rollback-user');
        INSERT INTO memberships(tenant_id,user_id,roles)
            SELECT lab_tenant(),id,ARRAY['Operator'] FROM users WHERE subject='rollback-user';
        INSERT INTO web_sessions(id,issuer,subject) VALUES ('{digest}','{identity}','rollback-user');
        COMMIT;
    """)
    with forward(lab) as port:

        def get(url: str, body: bytes = b"", csrf: str = "") -> tuple[int, Any]:
            with (
                socket.create_connection(("127.0.0.1", port), timeout=10) as raw,
                trust.wrap_socket(raw, server_hostname=HOST) as sock,
            ):
                headers = [
                    ("POST" if body else "GET") + " " + url + " HTTP/1.1",
                    "Host: " + HOST,
                    "Connection: close",
                    "Cookie: af_session=" + handle,
                ]
                if body:
                    headers.extend(
                        [
                            "Origin: https://" + HOST,
                            "Content-Type: application/json",
                            "Content-Length: " + str(len(body)),
                            "X-CSRF-Token: " + csrf,
                            "Idempotency-Key: rollback-test",
                        ]
                    )
                sock.sendall(("\r\n".join(headers) + "\r\n\r\n").encode() + body)
                with HTTPResponse(sock) as response:
                    response.begin()
                    if response.status not in (200, 202):
                        return response.status, response.getheader("X-AgentForge-State")
                    return response.status, json.load(response)

        def check(side: str) -> None:
            end = monotonic() + 90
            while monotonic() < end:
                try:
                    status, result = get("/version")
                    if (
                        side == MAINTENANCE
                        and (status, result) == (503, "maintenance")
                        and get("/api/v1/lab")[0] == 503
                    ):
                        return
                    if (
                        side != MAINTENANCE
                        and status == 200
                        and result["revision"] == m["revision"]
                        and get("/api/v1/lab")[0] == 200
                    ):
                        return
                except (OSError, ValueError):
                    pass
                sleep(2)
            raise TimeoutError("External route recovery")

        def fault(side: str) -> None:
            k("scale", "deployment/" + side + "-web", "--replicas=0")
            end = monotonic() + 100
            while monotonic() < end:
                if get("/version")[0] in (404, 502, 503, 504):
                    return
                sleep(2)
            raise AssertionError("Fault injection did not affect traffic")

        def twice(plan: dict[str, Any]) -> None:
            receipt = lab.folder / (plan["candidate"] + ".rollback.json")
            reverse(k, HOST, plan, receipt, check)
            state = active(k, HOST)
            first = receipt.read_bytes()
            reverse(k, HOST, plan, receipt, check)
            assert (
                active(k, HOST) == state
                and state[0] == plan["prior"]
                and receipt.read_bytes() == first
            )
            assert json.loads(first)["status"] == "ROLLED_BACK"

        check(BLUE)
        fault(BLUE)
        twice({**base, "candidate": BLUE, "prior": MAINTENANCE, "prior_workers": 0})
        for role in ("api", "web"):
            k("scale", "deployment/" + BLUE + "-" + role, "--replicas=1")
            k("rollout", "status", "deployment/" + BLUE + "-" + role, "--timeout=180s")
        switch(k, HOST, MAINTENANCE, BLUE, active(k, HOST)[1])
        check(BLUE)
        workflow = get("/api/v1/lab")[1]["workflow_version_id"]
        csrf = get("/api/v1/csrf")[1]["token"]
        body = json.dumps(
            {"incident_id": "INC-002", "strategy": "single", "workflow_version_id": workflow}
        ).encode()
        status, job = get("/api/v1/runs", body, csrf)
        assert status == 202
        path = "/api/v1/runs/" + str(UUID(job["id"]))
        assert get(path)[1]["state"] == "queued"
        apply_candidate(lab, m, chart, "forge", release=GREEN, edge=True, workers=0)
        switch(k, HOST, BLUE, GREEN, active(k, HOST)[1])
        check(GREEN)
        fault(GREEN)
        twice({**base, "candidate": GREEN, "prior": BLUE, "prior_workers": 1})
        end = monotonic() + 120
        while get(path)[1]["state"] != "succeeded":
            if monotonic() > end:
                raise TimeoutError("Pending work not resumed")
            sleep(2)
        assert sql("SELECT count(*) FROM runs;") == "1"
        assert sql("SELECT version_num FROM alembic_version;") == schema
        if promote_again:
            with exclusive(k):
                before = active(k, HOST)
                assert before[0] == BLUE
                # Fault injection only changed replicas. Restore those exact deployments
                # without touching the completed migration job or rebuilding any image.
                print("Rehearsal restoring isolated green replicas", flush=True)
                for role in ("api", "web"):
                    target = "deployment/" + GREEN + "-" + role
                    k("scale", target, "--replicas=1")
                    k("rollout", "status", target, "--timeout=180s")
                assert inspect_pods(lab, "forge", m, GREEN) == {"web", "api", "migrate"}
                cutover(k, HOST, before, GREEN, 1, 1)
                check(GREEN)
                assert get(path)[1]["state"] == "succeeded"
                assert sql("SELECT count(*) FROM runs;") == "1"
            return
        atomic(
            Path(".agentforge/evidence/089/rollback.json"),
            {
                "profile": "lab",
                "first": "maintenance",
                "upgrade": BLUE,
                "revision": m["revision"],
                "schema": schema,
                "repeated": True,
                "completed": 1,
            },
        )


if __name__ == "__main__":
    with workspace(True) as (lab, manifest, chart):
        exercise(lab, manifest, chart)
    print("Maintenance, TLS rollback, prior access, job recovery and repeat passed")
