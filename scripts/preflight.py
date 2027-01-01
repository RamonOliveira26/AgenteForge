"""Read-only target inspection. Do not load shell, kubeconfig or permissions from Git."""

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field

REPO = "RamonOliveira26/AgenteForge"
NAME = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
AUTHORIZATIONS = {
    "create_repository",
    "push_and_open_pr",
    "integrate",
    "publish_artifacts",
    "deploy_staging",
    "deploy_production",
    "publish_release",
    "change_visibility",
    "allow_paid_usage",
}
SECRETS = {"runtime", "migration", "oidc", "session", "test", "model", "tls"}
Target = Literal["staging", "production"]


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, hide_input_in_errors=True
    )


class Destination(Strict):
    context: str = ""
    namespace: str = ""
    cluster_uid: str = ""
    url: str = ""
    github_environment: str = ""
    oidc_issuer: str = ""
    secret_refs: dict[str, str] = Field(default_factory=dict)


class Operations(Strict):
    alert_receiver_ref: str = ""
    backup_target_ref: str = ""
    monitoring_url: str = ""
    postcheck_runner: str = ""


class Models(Strict):
    mode: Literal["local", "remote"] = "local"
    primary: str = ""
    fallback: str = ""
    price_table_ref: str = ""
    paid_budget_usd: float = Field(default=0, ge=0)


class Configuration(Strict):
    project: Literal["AgentForge"] = "AgentForge"
    version: Literal["1.0.0"] = "1.0.0"
    repository: str = REPO
    base_branch: str = "main"
    implementation_branch: str = "codex/agentforge-v1"
    registry: str = ""
    permissions: dict[str, bool] = Field(default_factory=dict)
    visibility: Literal["preserve", "public", "private"] = "preserve"
    license: str = ""
    staging: Destination = Field(default_factory=Destination)
    production: Destination = Field(default_factory=Destination)
    models: Models = Field(default_factory=Models)
    operations: Operations = Field(default_factory=Operations)

    def fingerprint(self) -> str:
        return sha256(
            json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()


class Inspection(Strict):
    cluster_uid: str
    context: str
    namespace: str
    account: str
    host: str
    issuer: str
    registry: str
    bindings: dict[str, str]
    quota_ready: bool
    postgres_ready: bool
    redis_tls_ready: bool
    backup_ref: str
    verified_at: datetime
    rpo_s: float
    rto_s: float


def load() -> Configuration:
    path = Path(".agentforge/targets.local.yaml")
    source = os.getenv("AF_TARGETS_JSON")
    if source is not None:
        data = json.loads(source)
    elif path.exists():
        if path.is_symlink() or path.stat().st_size > 32768:
            raise ValueError("Unexpected configuration")
        yaml = import_module("yaml")
        try:
            data = yaml.safe_load(path.read_text(encoding="utf8"))
        except yaml.YAMLError:
            raise ValueError("Invalid YAML") from None
    else:
        data = {}
    cfg = Configuration.model_validate(data)
    if set(cfg.permissions) - AUTHORIZATIONS:
        raise ValueError("Unknown permission")
    return cfg


def https(url: str, path: bool = False) -> bool:
    parsed = urlsplit(url)
    return bool(
        re.fullmatch(
            r"https://(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:/[a-zA-Z0-9._/-]+)?"
            if path
            else r"https://(?:[a-z0-9-]+\.)+[a-z]{2,63}",
            url,
        )
        and parsed.hostname
        and not parsed.hostname.endswith((".invalid", ".test", ".internal", ".local", ".localhost"))
        and ".." not in url
    )


def query(*args: str) -> str:
    return subprocess.check_output(args, text=True, timeout=20, stderr=subprocess.DEVNULL).strip()


def observe(cfg: Configuration, dest: Destination) -> Inspection:
    def k(*args: str) -> str:
        return query("kubectl", "--context", dest.context, "-n", dest.namespace, *args)

    if query("kubectl", "config", "current-context") != dest.context:
        raise ValueError("Context mismatch")
    cluster = k("get", "namespace", "kube-system", "-o", "jsonpath={.metadata.uid}")
    if cluster != dest.cluster_uid:
        raise ValueError("Cluster mismatch")
    namespace = k("get", "namespace", dest.namespace, "-o", "jsonpath={.metadata.name}")
    account = k("auth", "whoami", "-o", "jsonpath={.status.userInfo.username}")
    if account != os.getenv("AF_APPROVED_ACCOUNT"):
        raise ValueError("Unapproved account")
    names = {
        n: k("get", "secret", name, "-o", "jsonpath={.metadata.name}")
        for n, name in dest.secret_refs.items()
    }
    quota = json.loads(k("get", "resourcequota", "-o", "json"))["items"]
    status = json.loads(k("get", "configmap", "agentforge-service-validation", "-o", "json"))[
        "data"
    ]
    if sha256(status["inspection.json"].encode()).hexdigest() != os.getenv(
        "AF_APPROVED_INSPECTION_SHA256"
    ):
        raise ValueError("Missing platform attestation")
    health = Inspection.model_validate_json(status["inspection.json"])
    if (
        names != health.bindings
        or not quota
        or not all(row.get("status", {}).get("hard") for row in quota)
    ):
        raise ValueError("Missing platform checks")
    if (namespace, account, cluster) != (health.namespace, health.account, health.cluster_uid):
        raise ValueError("Service identity mismatch")
    with httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client:
        discovery = client.get(dest.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration")
        discovery.raise_for_status()
        if discovery.json().get("issuer") != dest.oidc_issuer:
            raise ValueError("OIDC issuer")
        registry = client.get("https://" + cfg.registry.split("/")[0] + "/v2/")
        if registry.status_code not in (200, 401):
            raise ValueError("Registry unavailable")
    return health


def evaluate(
    cfg: Configuration,
    target: Target,
    anchor: str,
    account: str,
    origin: str,
    inspect: Callable[[Configuration, Destination], Inspection] = observe,
) -> dict[str, Any]:
    d = cfg.production if target == "production" else cfg.staging
    other = cfg.staging if target == "production" else cfg.production
    ops = cfg.operations
    try:
        cluster = str(UUID(d.cluster_uid)) == d.cluster_uid
    except ValueError:
        cluster = False
    checks = {
        "repository": cfg.repository == REPO
        and origin
        in {
            "https://github.com/" + REPO + ".git",
            "https://github.com/" + REPO,
            "git@github.com:" + REPO + ".git",
        },
        "owner_approval": cfg.fingerprint() == anchor and bool(account),
        "deployment_permission": cfg.permissions.get("deploy_" + target, False),
        "cluster": cluster
        and bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.:_/@-]{0,199}", d.context))
        and not d.context.startswith(("k3d-", "kind-", "docker-desktop")),
        "scope": d.github_environment == target
        and bool(re.fullmatch(NAME, d.namespace))
        and not d.namespace.startswith(("default", "kube-")),
        "separation": (d.cluster_uid, d.namespace) != (other.cluster_uid, other.namespace)
        and d.url != other.url
        and (not other.oidc_issuer or d.oidc_issuer != other.oidc_issuer),
        "https": https(d.url),
        "oidc": https(d.oidc_issuer, True) and bool(
            re.fullmatch(r"/realms/[a-zA-Z0-9_-]+",urlsplit(d.oidc_issuer).path)
        ),
        "registry": bool(
            re.fullmatch(r"[a-z0-9.-]+\.[a-z]+/[a-z0-9_-]+(?:/[a-z0-9_-]+)*", cfg.registry)
        ),
        "secret_references": set(d.secret_refs) == SECRETS
        and len(set(d.secret_refs.values())) == len(SECRETS)
        and all(re.fullmatch(NAME, v) for v in d.secret_refs.values()),
        "operations": bool(
            ops.alert_receiver_ref and ops.postcheck_runner and https(ops.monitoring_url, True)
        ),
        "backup": bool(ops.backup_target_ref),
        "model": bool(
            cfg.models.mode == "local" and cfg.models.primary and cfg.models.paid_budget_usd == 0
        ),
    }
    live: dict[str, bool] = dict.fromkeys(
        ("verified_identity", "bindings", "services", "recent_restore"), False
    )
    if all(checks.values()):
        try:
            report = inspect(cfg, d)
            age = datetime.now(UTC) - report.verified_at
            live.update(
                verified_identity=(
                    report.account,
                    report.cluster_uid,
                    report.context,
                    report.namespace,
                    report.host,
                )
                == (account, d.cluster_uid, d.context, d.namespace, urlsplit(d.url).hostname),
                bindings=report.bindings == d.secret_refs
                and report.issuer == d.oidc_issuer
                and report.registry == cfg.registry,
                services=report.postgres_ready and report.redis_tls_ready and report.quota_ready,
                recent_restore=report.backup_ref == ops.backup_target_ref
                and timedelta(0) <= age < timedelta(hours=24)
                and 0 <= report.rpo_s <= 900
                and 0 <= report.rto_s <= 1800,
            )
        except (
            ValueError,
            KeyError,
            OSError,
            subprocess.SubprocessError,
            httpx.HTTPError,
            TypeError,
        ):
            pass
    checks.update(live)
    return {
        "target": target,
        "status": "PASS" if all(checks.values()) else "BLOCKED",
        "checks": checks,
    }


def preflight(target: Target) -> dict[str, Any]:
    try:
        return evaluate(
            load(),
            target,
            os.getenv("AF_APPROVED_CONFIG_SHA256", ""),
            os.getenv("AF_APPROVED_ACCOUNT", ""),
            query("git", "remote", "get-url", "--push", "origin"),
        )
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return {"status": "BLOCKED", "target": target, "reason": "invalid_configuration"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True, choices=["staging", "production"])
    result = preflight(parser.parse_args().target)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["status"] == "PASS" else 2)
