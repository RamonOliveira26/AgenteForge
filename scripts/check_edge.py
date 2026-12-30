"""Verify the ephemeral Traefik route and pod connectivity, including denials."""

import hashlib
import json
import re
import secrets
import socket
import ssl
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.client import HTTPResponse
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from uuid import UUID

from build_images import build
from check_chart import install
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.x509.oid import NameOID
from ingress_lab import ready
from kube_lab import Lab, cluster, database, import_storage
from tracking import atomic

HOST = "forge.invalid"


def cert(key: Ed25519PrivateKey, issuer: Ed25519PrivateKey, ca: bool) -> x509.Certificate:
    now = datetime.now(UTC)

    def name(label: str) -> x509.Name:
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, label)])

    root = name("AgentForge disposable root")
    builder = (
        x509.CertificateBuilder()
        .issuer_name(root)
        .subject_name(root if ca else name(HOST))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=2))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=0 if ca else None), critical=True)
    )
    if not ca:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False
        )
    return builder.sign(issuer, None)


def renew(lab: Lab, issuer: Ed25519PrivateKey) -> str:
    key = Ed25519PrivateKey.generate()
    leaf = cert(key, issuer, False)
    lab.apply(
        {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": "af-ingress"},
            "type": "kubernetes.io/tls",
            "stringData": {
                "tls.crt": leaf.public_bytes(serialization.Encoding.PEM).decode(),
                "tls.key": key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                ).decode(),
            },
        }
    )
    return leaf.fingerprint(hashes.SHA256()).hex()


@contextmanager
def forward(lab: Lab) -> Iterator[int]:
    ready(lab)
    with subprocess.Popen(
        [
            "kubectl",
            "--context",
            "k3d-" + lab.name,
            "-n",
            "kube-system",
            "port-forward",
            "--address=127.0.0.1",
            "service/traefik",
            ":443",
        ],
        env=lab.env,
        text=True,
        stdout=subprocess.PIPE,
    ) as proc:
        try:
            assert proc.stdout
            line = proc.stdout.readline()
            match = re.match(r"Forwarding from 127\.0\.0\.1:([0-9]+)", line)
            if not match:
                raise RuntimeError("Ingress forwarding failed")
            yield int(match[1])
        finally:
            proc.terminate()
            proc.wait(timeout=15)


def network(lab: Lab, image: str) -> None:
    labels = {"app.kubernetes.io/component": "observer", "app.kubernetes.io/instance": "forge"}
    lab.apply(
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": "observer", "labels": labels},
            "spec": {
                "automountServiceAccountToken": False,
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": 65532,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "containers": [
                    {
                        "name": "observer",
                        "image": image,
                        "imagePullPolicy": "Never",
                        "securityContext": {
                            "allowPrivilegeEscalation": False,
                            "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]},
                        },
                        "command": ["python", "-c", "import time; time.sleep(600)"],
                    }
                ],
            },
        }
    )
    lab.kubectl("wait", "--for=condition=Ready", "pod/observer", "--timeout=100s")
    sleep(4)

    def probe(source: str, role: str, port: int, allowed: bool) -> None:
        ip = lab.kubectl(
            "get",
            "pod",
            "-l",
            "app.kubernetes.io/component=" + role,
            "-o",
            "jsonpath={.items[0].status.podIP}",
        )
        assert ip
        status = lab.kubectl(
            "exec",
            source,
            "--",
            "python",
            "-c",
            """
import socket,sys
try:
    socket.create_connection((sys.argv[1],int(sys.argv[2])),timeout=3).close()
    print("open")
except OSError:
    print("blocked")
""",
            ip,
            str(port),
        )
        assert status == ("open" if allowed else "blocked"), (source, role, status)

    probe("deployment/forge-api", "db", 5432, True)
    probe("deployment/forge-worker", "queue", 6379, True)
    probe("observer", "api", 9411, True)
    probe("observer", "worker", 9411, True)
    probe("observer", "db", 5432, False)
    probe("deployment/forge-api", "web", 8080, False)
    probe("deployment/forge-worker", "api", 8100, False)
    probe("deployment/forge-api", "worker", 9411, False)
    print("Pod isolation and internal metrics passed", flush=True)


def stream(
    lab: Lab, port: int, root: x509.Certificate, issuer: Ed25519PrivateKey, leaf: str
) -> None:
    trust = ssl.create_default_context(
        cadata=root.public_bytes(serialization.Encoding.PEM).decode()
    )
    handle = secrets.token_urlsafe(48)
    digest = hashlib.sha256(handle.encode()).hexdigest()
    identity = "http://127.0.0.1:18180/realms/forge"
    lab.kubectl(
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
        data=f"""
        BEGIN;
        INSERT INTO users(issuer,subject) VALUES ('{identity}','tls-user');
        INSERT INTO memberships(tenant_id,user_id,roles)
            SELECT lab_tenant(),id,ARRAY['Operator'] FROM users WHERE subject='tls-user';
        INSERT INTO web_sessions(id,issuer,subject) VALUES ('{digest}','{identity}','tls-user');
        COMMIT;
    """,
    )

    @contextmanager
    def request(
        route: str, post: bytes = b"", csrf: str = ""
    ) -> Iterator[tuple[HTTPResponse, str]]:
        with (
            socket.create_connection(("127.0.0.1", port), timeout=10) as raw,
            trust.wrap_socket(raw, server_hostname=HOST) as sock,
        ):
            sock.settimeout(20)
            der = sock.getpeercert(binary_form=True)
            assert der
            fingerprint = hashlib.sha256(der).hexdigest()
            headers = [
                ("POST" if post else "GET") + " " + route + " HTTP/1.1",
                "Host: " + HOST,
                "Connection: close",
            ]
            if route.startswith("/api/"):
                headers.append("Cookie: af_session=" + handle)
            if post:
                headers.extend(
                    [
                        "Origin: https://" + HOST,
                        "Content-Type: application/json",
                        "Content-Length: " + str(len(post)),
                        "Idempotency-Key: tls-synthetic",
                        "X-CSRF-Token: " + csrf,
                    ]
                )
            sock.sendall(("\r\n".join(headers) + "\r\n\r\n").encode() + post)
            with HTTPResponse(sock) as reply:
                reply.begin()
                yield reply, fingerprint

    def wait(expected: str) -> None:
        end = monotonic() + 90
        while monotonic() < end:
            try:
                with request("/version") as (resp, actual):
                    if resp.status == 200 and expected == actual:
                        assert resp.getheader("X-Content-Type-Options") == "nosniff"
                        return
            except (ValueError, OSError):
                pass
            sleep(2)
        raise TimeoutError("Certificate refresh")

    wait(leaf)
    lab.kubectl("scale", "deployment/forge-worker", "--replicas=0")
    lab.kubectl(
        "wait", "--for=delete", "pod", "-l", "app.kubernetes.io/component=worker", "--timeout=180s"
    )
    with request("/api/v1/lab") as (response, _):
        assert response.status == 200
        workflow = json.load(response)["workflow_version_id"]
    with request("/api/v1/csrf") as (response, _):
        proof = json.load(response)["token"]
    data = json.dumps(
        {"incident_id": "INC-001", "strategy": "single", "workflow_version_id": workflow}
    ).encode()
    with request("/api/v1/runs", data, proof) as (response, _):
        assert response.status == 202, response.status
        run = str(UUID(json.load(response)["id"]))
    began = monotonic()
    with request("/api/v1/runs/" + run + "/stream") as (response, _):
        assert response.status == 200 and "text/event-stream" in str(
            response.getheader("Content-Type")
        )
        beats = 0
        while monotonic() - began < 65 and beats < 3:
            line = response.readline()
            if not line:
                raise ConnectionError("Premature SSE close")
            if line.startswith(b": heartbeat"):
                beats += 1
        assert beats == 3 and 28 <= monotonic() - began < 65
    elapsed = monotonic() - began
    lab.kubectl("scale", "deployment/forge-worker", "--replicas=1")
    lab.kubectl("rollout", "status", "deployment/forge-worker", "--timeout=150s")
    updated = renew(lab, issuer)
    assert updated != leaf
    wait(updated)
    end = monotonic() + 90
    while monotonic() < end:
        with request("/api/v1/runs/" + run) as (response, _):
            if response.status == 200 and json.load(response)["state"] == "succeeded":
                break
        sleep(2)
    else:
        raise TimeoutError("Backlog not recovered")
    atomic(
        Path(".agentforge/evidence/083/tls.json"),
        {
            "profile": "lab",
            "heartbeats": beats,
            "seconds": elapsed,
            "peer_changed": True,
            "hostname_verified": True,
            "network_denials": 4,
            "network_allows": 4,
        },
    )
    print(
        "TLS, authenticated SSE heartbeats, certificate change and job recovery passed",
        round(elapsed, 2),
    )


def exercise(assets: dict[str, Any]) -> None:
    with cluster(True) as lab:
        import_storage(lab)
        lab.load(*(v["image"] for v in assets.values()))
        database(lab)
        issuer = Ed25519PrivateKey.generate()
        root = cert(issuer, issuer, True)
        leaf = renew(lab, issuer)
        install(lab, assets, tls=True)
        network(lab, assets["worker"]["image"])
        with forward(lab) as port:
            stream(lab, port, root, issuer, leaf)


if __name__ == "__main__":
    exercise(build())
