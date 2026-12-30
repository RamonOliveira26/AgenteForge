"""Deploy a pinned Ingress controller only on isolated AgentForge lab nodes."""

import json
from time import monotonic, sleep
from typing import Any

from kube_lab import Lab, capacity

TRAEFIK = "docker.io/library/traefik:v3.8.3@sha256:1b619d8d1a5b81c0669c88bb131d09e8fbf578f5105e6d4bc516121ef7db0a09"
RBAC = "rbac.authorization.k8s.io"
SYSTEM = "kube-system"


def manifests() -> list[dict[str, Any]]:
    labels = {"app.kubernetes.io/name": "traefik"}
    name = "agentforge-ingress"
    verbs = ["get", "list", "watch"]
    service = {"kind": "ServiceAccount", "name": name, "namespace": SYSTEM}
    docs: list[dict[str, Any]] = [
        {
            "apiVersion": "v1",
            "kind": "ServiceAccount",
            "metadata": {"name": name, "namespace": SYSTEM},
        },
        {
            "apiVersion": "networking.k8s.io/v1",
            "kind": "IngressClass",
            "metadata": {"name": "traefik"},
            "spec": {"controller": "traefik.io/ingress-controller"},
        },
    ]
    for scope, meta, rules in [
        (
            "Role",
            {"name": name, "namespace": "forge"},
            [
                {
                    "apiGroups": [""],
                    "resources": ["services", "secrets", "endpoints"],
                    "verbs": verbs,
                },
                {
                    "apiGroups": ["discovery.k8s.io"],
                    "resources": ["endpointslices"],
                    "verbs": verbs,
                },
                {"apiGroups": ["networking.k8s.io"], "resources": ["ingresses"], "verbs": verbs},
            ],
        ),
        (
            "ClusterRole",
            {"name": name},
            [
                {
                    "apiGroups": ["networking.k8s.io"],
                    "resources": ["ingressclasses"],
                    "verbs": verbs,
                },
                {"apiGroups": [""], "resources": ["nodes"], "verbs": verbs},
            ],
        ),
    ]:
        docs.extend(
            [
                {"apiVersion": RBAC + "/v1", "kind": scope, "metadata": meta, "rules": rules},
                {
                    "apiVersion": RBAC + "/v1",
                    "kind": scope + "Binding",
                    "metadata": meta,
                    "roleRef": {"kind": scope, "name": name, "apiGroup": RBAC},
                    "subjects": [service],
                },
            ]
        )
    container = {
        "name": "traefik",
        "image": TRAEFIK,
        "imagePullPolicy": "IfNotPresent",
        "args": [
            "--entrypoints.websecure.address=:8443",
            "--entrypoints.websecure.http.tls=true",
            "--providers.kubernetesingress=true",
            "--providers.kubernetesingress.namespaces=forge",
            "--providers.kubernetesingress.ingressclass=traefik",
            "--global.checknewversion=false",
            "--global.sendanonymoususage=false",
        ],
        "ports": [{"name": "https", "containerPort": 8443}],
        "readinessProbe": {"tcpSocket": {"port": "https"}, "periodSeconds": 4},
        "securityContext": {
            "capabilities": {"drop": ["ALL"]},
            "allowPrivilegeEscalation": False,
            "readOnlyRootFilesystem": True,
            "runAsNonRoot": True,
            "runAsUser": 65532,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "resources": {
            "requests": {"cpu": "50m", "memory": "64Mi"},
            "limits": {"cpu": "1", "memory": "256Mi"},
        },
    }
    metadata = {"name": "traefik", "namespace": SYSTEM}
    docs.extend(
        [
            {
                "apiVersion": "apps/v1",
                "kind": "Deployment",
                "metadata": metadata,
                "spec": {
                    "replicas": 1,
                    "selector": {"matchLabels": labels},
                    "template": {
                        "metadata": {"labels": labels},
                        "spec": {"serviceAccountName": name, "containers": [container]},
                    },
                },
            },
            {
                "apiVersion": "v1",
                "kind": "Service",
                "metadata": metadata,
                "spec": {
                    "type": "ClusterIP",
                    "selector": labels,
                    "ports": [{"port": 443, "targetPort": "https"}],
                },
            },
        ]
    )
    return docs


def install_controller(lab: Lab) -> None:
    capacity(1024)
    for namespace in ("forge", SYSTEM):
        group = [d for d in manifests() if d["metadata"].get("namespace", SYSTEM) == namespace]
        lab.apply(*group, ns=namespace)
    print("Ingress resources installed in disposable cluster", flush=True)


def ready(lab: Lab) -> None:
    end = monotonic() + 900
    last = ""
    while monotonic() < end:
        pods = json.loads(
            lab.kubectl(
                "get", "pods", "-l", "app.kubernetes.io/name=traefik", "-o", "json", ns=SYSTEM
            )
        )["items"]
        for pod in pods:
            for container in pod["status"].get("containerStatuses", []):
                if container["ready"]:
                    print("Traefik is ready", flush=True)
                    return
                status = container["state"].get("waiting", {}).get("reason", "Starting")
                if status != last:
                    print("Traefik", status, flush=True)
                    last = status
                if status in {"CrashLoopBackOff", "CreateContainerConfigError", "InvalidImageName"}:
                    raise RuntimeError(status)
        sleep(8)
    raise TimeoutError("Controller was never ready")
