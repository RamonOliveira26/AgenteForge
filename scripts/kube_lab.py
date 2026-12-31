"""Own an ephemeral loopback k3d lab without reading the default kubeconfig."""

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from typing import Any

CHART = "deploy/agentforge"
K3S = "rancher/k3s:v1.35.12-k3s1@sha256:e3b28e9af06f7e25ca4a056d340ef52ca43d47f85b68455b723d72ef4e96a49a"
DATABASE = "af-lab-postgres:4ddcf75a487f"
REDIS = "af-lab-redis:7f7d30b7fdd0"


def capacity(minimum_mib: int = 2048) -> None:
    roots = {Path.cwd(), Path(gettempdir())}
    if os.name == "nt":
        roots.add(Path(os.environ["LOCALAPPDATA"]))
    free = min(shutil.disk_usage(root).free for root in roots)
    if free < minimum_mib * 1024**2:
        raise OSError(f"Low disk space for disposable cluster ({free // 1024**2} MiB free)")


def import_storage(lab: "Lab") -> None:
    compose = Path("compose.yaml").read_text(encoding="utf8")
    for role, target in (("postgres", DATABASE), ("redis", REDIS)):
        source = re.findall(r"image: (" + role + r":[^\s]+@sha256:[a-f0-9]{64})", compose)
        if len(source) != 1 or not source[0].split("@sha256:")[1].startswith(target.split(":")[1]):
            raise ValueError("Unknown fixture image")
        execute("docker", "tag", source[0], target)
    lab.load(DATABASE, REDIS)


def execute(
    *args: str, data: str | None = None, env: dict[str, str] | None = None, timeout: int = 300
) -> str:
    proc = subprocess.run(
        args,
        check=False,
        input=data,
        env=env,
        timeout=timeout,
        text=True,
        encoding="utf8",
        capture_output=True,
    )
    if proc.returncode:
        if data is None:
            print(proc.stderr[-1800:])
        raise RuntimeError(f"{args[0]} operation failed ({proc.returncode})")
    return proc.stdout.strip()


@dataclass(frozen=True)
class Lab:
    name: str
    folder: Path
    ingress: bool = False

    @property
    def env(self) -> dict[str, str]:
        if not re.fullmatch("af-[a-f0-9]{10}", self.name):
            raise ValueError("Disposable cluster required")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("KUBE", "HELM_"))}
        env.update(
            KUBECONFIG=str(self.folder / "kubeconfig"),
            K3D_HOME=str(self.folder),
            HELM_CACHE_HOME=str(self.folder / "cache"),
            HELM_CONFIG_HOME=str(self.folder / "config"),
            HELM_DATA_HOME=str(self.folder / "data"),
        )
        return env

    def kubectl(self, *args: str, ns: str = "forge", data: str | None = None) -> str:
        return execute(
            "kubectl",
            "--context",
            "k3d-" + self.name,
            "--namespace",
            ns,
            *args,
            env=self.env,
            data=data,
        )

    def helm(self, *args: str, ns: str = "forge") -> str:
        return execute(
            "helm",
            "--kube-context",
            "k3d-" + self.name,
            "--namespace",
            ns,
            *args,
            env=self.env,
            timeout=520,
        )

    def apply(self, *docs: dict[str, Any], ns: str = "forge") -> None:
        self.kubectl(
            "apply",
            "--server-side",
            "-f",
            "-",
            ns=ns,
            data=json.dumps({"apiVersion": "v1", "kind": "List", "items": docs}),
        )

    def load(self, *images: str) -> None:
        node = "k3d-" + self.name + "-server-0"
        env = self.env
        label = execute(
            "docker", "inspect", "--format", '{{index .Config.Labels "k3d.cluster"}}', node
        )
        if label != self.name:
            raise PermissionError("Wrong cluster node")
        capacity(1536)
        print("Streaming", len(images), "images to", self.name, flush=True)
        # Send the shared layers once, without an extra archive on the host.
        with subprocess.Popen(
            ["docker", "image", "save", *images], stdout=subprocess.PIPE, env=env
        ) as src:
            assert src.stdout
            try:
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        "-i",
                        node,
                        "ctr",
                        "images",
                        "import",
                        "--local",
                        "--compress-blobs",
                        "-",
                    ],
                    stdin=src.stdout,
                    stdout=subprocess.DEVNULL,
                    check=True,
                    timeout=480,
                    env=env,
                )
            finally:
                src.stdout.close()
                if src.poll() is None:
                    try:
                        src.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        src.kill()
            if src.wait():
                raise RuntimeError("Image transfer failed")
        imported = execute("docker", "exec", node, "ctr", "images", "ls", "-q").splitlines()
        if not all("docker.io/library/" + ref in imported for ref in images):
            raise RuntimeError("Missing imported tags")


@contextmanager
def cluster(ingress: bool = False, *, oci_bytes: int = 0) -> Iterator[Lab]:
    if os.environ.get("AF_PROFILE", "lab") != "lab" or os.environ.get("DOCKER_HOST"):
        raise PermissionError("Local Docker lab required")
    # The signed lab path streams compressed OCI layers without host tar files.
    # Budget the full set, storage fixtures and a 1 GiB free-space reserve.
    if oci_bytes < 0:
        raise ValueError("Invalid image inventory")
    capacity(1536 + (oci_bytes + 1048575) // 1048576 if oci_bytes else 2048)
    if not execute(
        "docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    ).startswith(("npipe://", "unix://")):
        raise PermissionError("Local engine socket required")
    if subprocess.run(
        ["docker", "image", "inspect", K3S], capture_output=True, check=False, timeout=30
    ).returncode:
        capacity()
        print("Fetching pinned K3s node", flush=True)
        execute("docker", "pull", K3S, timeout=1200)
        capacity()
    with TemporaryDirectory() as folder:
        lab = Lab("af-" + secrets.token_hex(5), Path(folder), ingress)
        print("Disposable cluster", lab.name, flush=True)
        with socket.socket() as local:
            local.bind(("127.0.0.1", 0))
            api = "127.0.0.1:" + str(local.getsockname()[1])
        try:
            execute(
                "k3d",
                "cluster",
                "create",
                lab.name,
                "--servers",
                "1",
                "--agents",
                "0",
                "--no-lb",
                "--image",
                K3S,
                "--api-port",
                api,
                "--kubeconfig-update-default=false",
                "--kubeconfig-switch-context=false",
                "--k3s-arg",
                "--disable=metrics-server@server:0",
                "--k3s-arg",
                "--disable=traefik@server:0",
                "--wait",
                "--timeout",
                "240s",
                env=lab.env,
                timeout=360,
            )
            config = Path(lab.env["KUBECONFIG"])
            config.write_text(
                execute("k3d", "kubeconfig", "get", lab.name, env=lab.env) + "\n", encoding="utf8"
            )
            config.chmod(0o600)
            server = lab.kubectl(
                "config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}"
            )
            if server != "https://" + api:
                raise ValueError("Unexpected cluster endpoint")
            nodes = json.loads(lab.kubectl("get", "nodes", "-o", "json"))["items"]
            if [n["metadata"]["name"] for n in nodes] != ["k3d-" + lab.name + "-server-0"]:
                raise ValueError("Unexpected cluster identity")
            yield lab
        finally:
            execute("k3d", "cluster", "delete", lab.name, env=lab.env)


def database(lab: Lab, ns: str = "forge") -> None:
    capacity(1024)
    lab.kubectl("create", "namespace", ns)
    if lab.ingress and ns == "forge":
        from ingress_lab import install_controller

        install_controller(lab)
    admin, worker, queue = (secrets.token_hex(32) for _ in range(3))

    def binding(name: str, data: dict[str, str]) -> dict[str, Any]:
        return {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": name},
            "stringData": data,
        }

    fixtures = {
        p.name: p.read_text(encoding="utf8") for p in Path("examples/incidents").glob("*.json")
    }
    lab.apply(
        binding(
            "af-migration",
            {"database-url": f"postgresql://forge:{admin}@db/forge", "runtime-password": worker},
        ),
        binding(
            "af-runtime",
            {
                "database-url": f"postgresql://forge_app:{worker}@db/forge",
                "redis-url": f"redis://:{queue}@queue:6379/0",
            },
        ),
        binding(
            "postgres-local",
            {
                "POSTGRES_USER": "forge",
                "POSTGRES_PASSWORD": admin,
                "PGDATA": "/var/lib/postgresql/data/pgdata",
            },
        ),
        binding("queue-local", {"REDISCLI_AUTH": queue}),
        {
            "apiVersion": "v1",
            "kind": "ConfigMap",
            "metadata": {"name": "af-fixtures"},
            "data": fixtures,
        },
        ns=ns,
    )
    for name, port, image, uid, binding_name, health in [
        # The temporary init server listens on a socket and stops before TCP startup.
        (
            "db",
            5432,
            DATABASE,
            70,
            "postgres-local",
            ["pg_isready", "-h", "127.0.0.1", "-U", "forge", "-d", "forge"],
        ),
        ("queue", 6379, REDIS, 999, "queue-local", ["redis-cli", "ping"]),
    ]:
        labels = {"app.kubernetes.io/component": name}
        volumes = {
            "db": [
                ("/var/lib/postgresql/data", "data"),
                ("/var/run/postgresql", "socket"),
                ("/tmp", "tmp"),
            ],
            "queue": [("/data", "data")],
        }[name]
        app: dict[str, Any] = {
            "name": name,
            "image": image,
            "imagePullPolicy": "Never",
            "envFrom": [{"secretRef": {"name": binding_name}}],
            "securityContext": {
                "readOnlyRootFilesystem": True,
                "allowPrivilegeEscalation": False,
                "capabilities": {"drop": ["ALL"]},
            },
            "volumeMounts": [{"name": v, "mountPath": m} for m, v in volumes],
            "readinessProbe": {
                "exec": {"command": health},
                "periodSeconds": 3,
                "timeoutSeconds": 3,
            },
        }
        if name == "queue":
            app["command"] = ["sh", "-ec", 'exec redis-server --requirepass "$REDISCLI_AUTH"']
        lab.apply(
            {
                "apiVersion": "v1",
                "kind": "Service",
                "metadata": {"name": name},
                "spec": {"selector": labels, "ports": [{"port": port}]},
            },
            {
                "apiVersion": "v1",
                "kind": "Pod",
                "metadata": {"name": name, "labels": labels},
                "spec": {
                    "securityContext": {
                        "runAsNonRoot": True,
                        "runAsUser": uid,
                        "runAsGroup": uid,
                        "fsGroup": uid,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "automountServiceAccountToken": False,
                    "containers": [app],
                    "volumes": [{"name": v, "emptyDir": {}} for _, v in volumes],
                },
            },
            ns=ns,
        )
    lab.kubectl("wait", "--for=condition=Ready", "pod/db", "pod/queue", "--timeout=150s", ns=ns)
    wait_for_storage_dns(lab, ns)


def wait_for_storage_dns(lab: Lab, ns: str) -> None:
    """A new K3s node can accept pods before its service resolver is ready."""
    lab.kubectl(
        "wait",
        "--for=condition=Available",
        "deployment/coredns",
        "--timeout=240s",
        ns="kube-system",
    )
    for service in ("db", "queue"):
        address = lab.kubectl("get", "service", service, "-o", "jsonpath={.spec.clusterIP}", ns=ns)
        resolved = lab.kubectl(
            "exec",
            "db",
            "--",
            "sh",
            "-ec",
            'i=0; until getent hosts "$1"; do i=$((i+1)); [ "$i" -lt 10 ] || exit 1; sleep 2; done',
            "dns-check",
            # The database pod's own short name resolves to its pod IP via /etc/hosts.
            f"{service}.{ns}.svc.cluster.local",
            ns=ns,
        )
        if not address or {line.split()[0] for line in resolved.splitlines() if line.strip()} != {
            address
        }:
            raise RuntimeError("Unexpected storage destination for " + service)
    print("Storage DNS verified in", ns, flush=True)
