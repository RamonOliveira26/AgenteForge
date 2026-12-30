"""Signed inventory, content-addressed assets and exact revision reuse."""

import json
import os
import re
import ssl
import subprocess
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
from build_images import TARGETS, VERSION, build, prepare
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from kube_lab import capacity
from oci import CHART, HELM, Registry, digest, encode
from preflight import REPO, load
from supply import CACHE, classify, scan
from supply import VERSION as SCANNER
from tracking import atomic, git, lock

JSON = "application/json"
NAME = "agentforge-release"
COMPATIBILITY = {"api": "v1", "schema_min": "0033", "rollback": "expand-only"}
REQUIRED_FILES = {"provenance.json", "agentforge.tgz"} | {
    f"{role}.{report}.json" for role in TARGETS for report in ("scan", "cdx")
}


def verify(
    envelope: dict[str, Any],
    trusted: Ed25519PublicKey,
    issuer: str,
    revision: str,
    namespace: str,
    *,
    lab: bool,
) -> dict[str, Any]:
    try:
        manifest: dict[str, Any] = envelope["manifest"]
        trusted.verify(bytes.fromhex(envelope["signature"]), encode(manifest))
    except (InvalidSignature, KeyError, ValueError, TypeError) as exc:
        raise ValueError("Untrusted release") from exc
    expected = {
        "version": VERSION,
        "repository": REPO,
        "revision": revision,
        "registry": namespace,
        "issuer": issuer,
        "mode": "lab" if lab else "release",
        "format": 1,
    }
    if any(manifest.get(k) != v for k, v in expected.items()) or (
        not lab and not re.fullmatch(r"[0-9a-f]{40}", revision)
    ):
        raise ValueError("Wrong release scope")
    if set(manifest["assets"]) != {*TARGETS, "chart", "evidence"}:
        raise ValueError("Incomplete release")
    for role, item in manifest["assets"].items():
        if (
            item["repository"] != namespace + "/agentforge-" + role
            or item["name"] != "agentforge-" + role
            or item["size"] <= 0
        ):
            raise ValueError("Asset origin mismatch")
        for key in ("digest", "config"):
            if not re.fullmatch("sha256:[a-f0-9]{64}", item[key]):
                raise ValueError("Unpinned asset")
    if manifest.get("compatibility") != COMPATIBILITY:
        raise ValueError("Incompatible release")
    if set(manifest.get("checksums", {})) != REQUIRED_FILES or not all(
        re.fullmatch("[0-9a-f]{64}", v) for v in manifest["checksums"].values()
    ):
        raise ValueError("No file checksums")
    return manifest


def lookup(reg: Registry, revision: str) -> dict[str, Any] | None:
    if not re.fullmatch("[a-f0-9]{40}|preview-[a-f0-9]{64}", revision):
        raise ValueError("Bad release revision")
    base = reg.base(NAME) + "/manifests/" + revision
    head = reg.client.head(base, headers={"Accept": "application/vnd.oci.image.manifest.v1+json"})
    if head.status_code == 404:
        return None
    head.raise_for_status()
    descriptor = json.loads(reg.fetch(NAME, head.headers["Docker-Content-Digest"]))
    (layer,) = descriptor["layers"]
    envelope: dict[str, Any] = json.loads(reg.fetch(NAME, layer["digest"], True))
    return envelope


def materialize(reg: Registry, manifest: dict[str, Any], folder: Path) -> None:
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for role, item in manifest["assets"].items():
        name = item["name"]
        info = json.loads(reg.fetch(name, item["digest"]))
        if (
            info["config"]["digest"] != item["config"]
            or info["annotations"]["org.opencontainers.image.revision"] != manifest["revision"]
        ):
            raise ValueError("Config mismatch")
        config = json.loads(reg.fetch(name, item["config"], True))
        if role in TARGETS:
            if (
                config["config"]["Labels"]["org.opencontainers.image.revision"]
                != manifest["revision"]
            ):
                raise ValueError("Incorrect build")
        else:
            paths = ["agentforge.tgz"] if role == "chart" else config["paths"]
            for path, layer in zip(paths, info["layers"], strict=True):
                if (
                    not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,90}", path)
                    or path not in manifest["checksums"]
                ):
                    raise ValueError("Bad attachment")
                data = reg.fetch(name, layer["digest"], True)
                if sha256(data).hexdigest() != manifest["checksums"][path]:
                    raise ValueError("Attachment mismatch")
                (folder / path).write_bytes(data)
    for filename, expected in manifest["checksums"].items():
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,90}", filename)
            or sha256((folder / filename).read_bytes()).hexdigest() != expected
        ):
            raise ValueError("Incomplete material")


def inventory(folder: Path, images: dict[str, Any], *, lab_scan: bool = False) -> list[str]:
    scanner = os.environ.get("AF_TRIVY", "trivy")
    if (
        subprocess.check_output([scanner, "--version"], text=True).splitlines()[0]
        != "Version: " + SCANNER
    ):
        raise ValueError("Wrong scanner")
    meta = json.loads((CACHE / "db/metadata.json").read_bytes())
    if (
        not timedelta(0)
        <= datetime.now(UTC) - datetime.fromisoformat(meta["UpdatedAt"])
        < timedelta(hours=48)
    ):
        raise ValueError("Scanner database too old")
    attachments = []
    for role, image in images.items():
        if lab_scan:
            capacity(1024)
        raw = scan(scanner, image["id"], False, folder / role)
        status = classify(raw, role, [], datetime.now(UTC).date())
        atomic(folder / (role + ".scan.json"), status)
        if status["status"] != "PASS":
            raise ValueError("Image scan blocked: " + role)
        attachments.extend([role + ".scan.json", role + ".cdx.json"])
    return attachments


def assemble(
    reg: Registry,
    folder: Path,
    issuer: str,
    private: Ed25519PrivateKey,
    trust: Ed25519PublicKey,
    *,
    lab: bool,
) -> dict[str, Any]:
    with TemporaryDirectory() as tree:
        revision = prepare(Path(tree), not lab)
    previous = lookup(reg, revision)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if previous is not None:
        manifest = verify(previous, trust, issuer, revision, reg.namespace, lab=lab)
        materialize(reg, manifest, folder)
        atomic(folder / "release-manifest.json", previous)
        print("Verified previous build", revision)
        return previous
    if private.public_key() != trust:
        raise PermissionError("Unrecognized builder key")
    assets = {}
    images = build(release=not lab)
    files = inventory(folder, images, lab_scan=lab)
    for role, image in images.items():
        if image["revision"] != revision:
            raise ValueError("Build inputs changed")
        if lab:
            capacity(1024)
        assets[role] = reg.image(role, image["id"], revision)
        if assets[role]["config"] != image["id"]:
            raise ValueError("Unexpected image identity")
    with TemporaryDirectory() as tmp:
        subprocess.run(["helm", "package", "deploy/agentforge", "--destination", tmp], check=True)
        (package,) = Path(tmp).glob("*.tgz")
        chart = package.read_bytes()
        (folder / "agentforge.tgz").write_bytes(chart)
    chart_name = "agentforge-chart"
    from importlib import import_module

    description = import_module("yaml").safe_load(
        subprocess.check_output(["helm", "show", "chart", str(folder / "agentforge.tgz")])
    )
    assets["chart"] = reg.publish(
        chart_name,
        revision,
        reg.blob(chart_name, HELM, encode(description)),
        [reg.blob(chart_name, CHART, chart)],
        revision,
    )
    atomic(
        folder / "provenance.json",
        {
            "source": REPO,
            "builder": issuer,
            "revision": revision,
            "time": datetime.now(UTC).isoformat(),
            "recipe": "scripts/artifacts.py",
            "inputs": {
                p: sha256(Path(p).read_bytes()).hexdigest()
                for p in (
                    "uv.lock",
                    "apps/web/pnpm-lock.yaml",
                    "deploy/images/runtime.Dockerfile",
                    "deploy/images/web.Dockerfile",
                    "deploy/images/static.go",
                    "deploy/images/static_test.go",
                )
            },
            "subjects": assets,
        },
    )
    files.append("provenance.json")
    evidence_name = "agentforge-evidence"
    assets["evidence"] = reg.publish(
        evidence_name,
        revision,
        reg.blob(evidence_name, JSON, encode({"paths": files})),
        [reg.blob(evidence_name, JSON, (folder / p).read_bytes()) for p in files],
        revision,
    )
    result = {
        "format": 1,
        "version": VERSION,
        "repository": REPO,
        "revision": revision,
        "issuer": issuer,
        "registry": reg.namespace,
        "mode": "lab" if lab else "release",
        "assets": assets,
        "compatibility": COMPATIBILITY,
        "checksums": {
            p: sha256((folder / p).read_bytes()).hexdigest() for p in [*files, "agentforge.tgz"]
        },
    }
    envelope = {"manifest": result, "signature": private.sign(encode(result)).hex()}
    verify(envelope, trust, issuer, revision, reg.namespace, lab=lab)
    materialize(reg, result, folder)
    reg.publish(
        NAME,
        revision,
        reg.blob(NAME, JSON, b"{}"),
        [reg.blob(NAME, JSON, encode(envelope))],
        revision,
    )
    if lookup(reg, revision) != envelope:
        raise ValueError("Registry readback failed")
    atomic(folder / "release-manifest.json", envelope)
    print("Signed release manifest", digest(encode(result)))
    return envelope


def publish() -> None:
    cfg = load()
    sha = git("rev-parse", "HEAD")
    if (
        not cfg.permissions.get("publish_artifacts")
        or cfg.repository != REPO
        or not cfg.license
        or cfg.fingerprint() != os.getenv("AF_APPROVED_CONFIG_SHA256")
        or git("remote", "get-url", "origin") != "https://github.com/" + REPO + ".git"
        or os.getenv("AF_TRUSTED_REVISION") != sha
        or os.getenv("AF_APPROVED_REGISTRY") != cfg.registry
        or git("ls-remote", "origin", "refs/heads/" + cfg.base_branch).split()[0] != sha
    ):
        raise PermissionError("Approved source, license, revision and registry required")
    trust = Ed25519PublicKey.from_public_bytes(bytes.fromhex(os.environ["AF_BUILDER_TRUST"]))
    key = Ed25519PrivateKey.from_private_bytes(Path(os.environ["AF_SIGNING_KEY_FILE"]).read_bytes())
    tls = ssl.create_default_context(cafile=os.environ["AF_REGISTRY_CA_FILE"])
    tls.load_cert_chain(os.environ["AF_REGISTRY_CERT_FILE"], os.environ["AF_REGISTRY_KEY_FILE"])
    with (
        lock(),
        httpx.Client(verify=tls, timeout=120, trust_env=False, follow_redirects=False) as client,
    ):
        assemble(
            Registry(client, cfg.registry),
            Path(".agentforge/artifacts") / sha,
            os.environ["AF_BUILDER_ID"],
            key,
            trust,
            lab=False,
        )


if __name__ == "__main__":
    publish()
