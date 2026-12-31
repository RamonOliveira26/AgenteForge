"""External reads are authoritative. Each writer is subject to an independent guard."""

import json
import os
import ssl
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from artifacts import lookup, materialize, publish, verify
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from oci import Registry, digest, encode
from preflight import Configuration, Target, preflight, query
from release_github import allow, checks, push_tag, release, tag
from release_monitor import home
from release_state import WINDOWS, Conflict, Data, Pending
from tracking import atomic, git

from deploy import receipt_path, smoke


class External:
    def __init__(self, cfg: Configuration):
        self.cfg = cfg
        self.m: Data = {}
        self.folder = Path(".agentforge/artifacts") / git("rev-parse", "HEAD")

    def registry(self, sha: str) -> Data | None:
        if self.cfg.fingerprint() != os.environ.get(
            "AF_APPROVED_CONFIG_SHA256"
        ) or self.cfg.registry != os.getenv("AF_APPROVED_REGISTRY"):
            raise Pending("registry_authorization")
        trust = Ed25519PublicKey.from_public_bytes(bytes.fromhex(os.environ["AF_BUILDER_TRUST"]))
        ctx = ssl.create_default_context(cafile=os.environ["AF_REGISTRY_CA_FILE"])
        ctx.load_cert_chain(os.environ["AF_REGISTRY_CERT_FILE"], os.environ["AF_REGISTRY_KEY_FILE"])
        with httpx.Client(verify=ctx, trust_env=False, timeout=90) as client:
            reg = Registry(client, self.cfg.registry)
            envelope = lookup(reg, sha)
            if envelope is None:
                return None
            self.m = verify(
                envelope, trust, os.environ["AF_BUILDER_ID"], sha, self.cfg.registry, lab=False
            )
            materialize(reg, self.m, self.folder)
            atomic(self.folder / "release-manifest.json", envelope)
            return self.m

    def observation(self) -> Data:
        folder = home(self.m["revision"])
        path = folder / "observations.json"
        if (folder / "incident.json").exists():
            raise Conflict("Incident open")
        if not path.exists():
            raise Pending("durable_monitor")
        state: Data = json.loads(path.read_bytes())
        if (
            state["mode"] != "release"
            or state["revision"] != self.m["revision"]
            or state["manifest"] != digest(encode(self.m))
        ):
            raise Conflict("Wrong monitor")
        if state["status"] == "INCIDENT_OPEN":
            raise Conflict("Incident open")
        if not state["samples"] or not timedelta(0) <= datetime.now(UTC) - datetime.fromisoformat(
            state["samples"][-1]["checked"]
        ) < timedelta(minutes=3):
            raise Pending("monitor_no_recent_samples")
        return state

    def installed(self, target: Target) -> Data | None:
        if preflight(target)["status"] != "PASS":
            raise Pending(target + "_bindings")
        d = self.cfg.production if target == "production" else self.cfg.staging
        path = receipt_path(target, self.m)
        if not path.exists():
            return None
        record = json.loads(path.read_bytes())
        if (
            record["status"] != "ACTIVE"
            or record["manifest"] != digest(encode(self.m))
            or record["namespace"] != d.namespace
        ):
            raise Conflict("Reconcile deployment")
        rows = json.loads(
            query(
                "kubectl",
                "--context",
                d.context,
                "-n",
                d.namespace,
                "get",
                "pods",
                "-l",
                "app.kubernetes.io/instance=" + record["current"],
                "-o",
                "json",
            )
        )["items"]
        seen = set()
        for pod in rows:
            if pod["metadata"].get("deletionTimestamp"):
                continue
            role = pod["metadata"]["labels"]["app.kubernetes.io/component"]
            if role == "migrate":
                continue
            entry = self.m["assets"][role]
            (container,) = pod["status"]["containerStatuses"]
            if (
                pod["spec"]["containers"][0]["image"] != entry["repository"] + "@" + entry["digest"]
                or not any(v in container["imageID"] for v in (entry["config"], entry["digest"]))
                or not container["ready"]
            ):
                raise Conflict("Unexpected live image")
            seen.add(role)
        if seen != {"web", "api", "worker"}:
            raise Pending("incomplete_workloads")
        smoke(d, self.m)
        return {
            "side": record["current"],
            "acceptance": record["acceptance"],
            "backup": record["backup"],
        }

    def probe(self, name: str, ident: Data) -> Data | None:
        sha = ident["revision"]
        proof: Data = {}
        if name == "integrate":
            proof = checks(sha)
            tag(sha)
        elif name == "artifacts":
            m = self.registry(sha)
            if not m:
                return None
            proof = {"manifest": digest(encode(m))}
        elif name in ("staging", "production"):
            if name == "production" and self.installed("staging") is None:
                raise Conflict("Lost staging acceptance")
            deployed = self.installed("production" if name == "production" else "staging")
            if not deployed:
                return None
            proof = deployed
        elif name == "arm":
            self.observation()
            proof = {"runner": self.cfg.operations.postcheck_runner}
        elif name == "approval":
            self.observation()
            if (
                self.cfg.fingerprint() != os.getenv("AF_APPROVED_CONFIG_SHA256")
                or os.getenv("AF_PRODUCTION_APPROVAL") != ident["manifest"]
                or os.getenv("AF_APPROVED_WINDOW") != ident["manifest"]
                or preflight("production")["status"] != "PASS"
            ):
                raise Pending("NO_GO")
            gate = subprocess.run(
                [sys.executable, "-m", "scripts.readiness"],
                timeout=90,
                capture_output=True,
                env={
                    **os.environ,
                    "AF_GATE_ENV": "production",
                    "AF_GATE_SHA": sha,
                    "AF_GATE_DIGEST": ident["manifest"].removeprefix("sha256:"),
                },
                check=False,
            )
            if gate.returncode or json.loads(gate.stdout)["status"] != "PASS":
                raise Pending("readiness")
            proof = {"decision": "GO"}
        elif name in ("stability", "observation"):
            state = self.observation()
            windows = state["windows"]
            required = WINDOWS if name == "observation" else WINDOWS[:2]
            if not all(str(i) in windows for i in required):
                raise Pending("monitoring")
            proof = {
                "checks": [windows[str(i)]["checked"] for i in required],
                "traffic": state["traffic"],
            }
        elif name == "tag":
            ref = tag(sha)
            if not ref:
                return None
            proof = {"tag": ref}
        elif name == "release":
            url = release(sha, self.folder, self.m, write=False)
            if not url:
                return None
            proof = {"url": url}
        else:
            raise Conflict("Unexpected operation")
        return {**ident, **proof}

    def apply(self, name: str, ident: Data) -> None:
        if self.cfg.fingerprint() != os.environ.get("AF_APPROVED_CONFIG_SHA256"):
            raise Pending("configuration_approval")
        if name == "artifacts":
            publish()
        elif name in ("staging", "production"):
            self.observation()
            if os.getenv("AF_ENVIRONMENT") != name:
                raise Pending("protected_" + name + "_runner")
            if name == "production":
                self.probe("approval", ident)
            subprocess.run(
                [
                    sys.executable,
                    "scripts/deploy.py",
                    name,
                    "--manifest",
                    str(self.folder / "release-manifest.json"),
                ],
                check=True,
                timeout=3600,
            )
        elif name in ("tag", "release"):
            allow(self.cfg, ident)
            self.probe("stability", ident)
            if self.installed("production") is None:
                raise Pending("production_inactive")
            if name == "tag":
                push_tag(ident["revision"])
            else:
                release(ident["revision"], self.folder, self.m, write=True)
        else:
            raise Pending(name)
