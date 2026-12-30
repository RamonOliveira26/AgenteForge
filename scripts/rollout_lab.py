"""Use digests from a verified lab signature, including the unmodified Helm package."""

import hashlib
import io
import json
import re
import subprocess
import tarfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from artifacts import assemble, verify
from build_images import TARGETS
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from kube_lab import Lab, capacity, cluster, import_storage
from lab_registry import local_registry
from oci import MANIFEST, Registry, descriptor, digest, encode


def image_bundle(reg: Registry, manifest: dict[str, Any]) -> bytes:
    """One OCI layout per lab, sharing blobs by digest instead of saving local tar files."""
    if manifest["mode"] != "lab":
        raise PermissionError("Lab images only")
    images = []
    chunks: dict[str, tuple[str, int]] = {}
    metadata: dict[str, bytes] = {}
    limit = 128 * 1024**2
    for role in TARGETS:
        asset = manifest["assets"][role]
        image = reg.fetch(asset["name"], asset["digest"])
        info = json.loads(image)
        item = descriptor(MANIFEST, image)
        if item["digest"] != asset["digest"] or info["config"]["digest"] != asset["config"]:
            raise ValueError("Registry identity changed")
        item["annotations"] = {
            "io.containerd.image.name": asset["repository"] + "@" + asset["digest"],
        }
        images.append(item)
        metadata[item["digest"]] = image
        size = len(image)
        for ref in [info["config"], *info["layers"]]:
            key = ref["digest"]
            if not re.fullmatch("sha256:[0-9a-f]{64}", key) or not 0 < ref["size"] <= limit:
                raise ValueError("Invalid descriptor")
            size += ref["size"]
            if chunks.setdefault(key, (asset["name"], ref["size"]))[1] != ref["size"]:
                raise ValueError("Conflicting layer sizes")
        if size != asset["size"]:
            raise ValueError("Unexpected inventory size")
    if sum(v[1] for v in chunks.values()) + sum(map(len, metadata.values())) > limit:
        raise ValueError("Image set exceeds bounded in-memory import")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:

        def put(name: str, data: bytes) -> None:
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))

        put("oci-layout", encode({"imageLayoutVersion": "1.0.0"}))
        put("index.json", encode({"schemaVersion": 2, "manifests": images}))
        for key, image in metadata.items():
            put("blobs/sha256/" + key[7:], image)
        for key, (name, size) in chunks.items():
            raw = reg.fetch(name, key, True)
            if len(raw) != size or digest(raw) != key:
                raise ValueError("Layer integrity mismatch")
            put("blobs/sha256/" + key[7:], raw)
    return buffer.getvalue()


def load_images(lab: Lab, bundle: bytes, manifest: dict[str, Any]) -> None:
    if manifest["mode"] != "lab" or not re.fullmatch("af-[0-9a-f]{10}", lab.name):
        raise PermissionError("Lab import only")
    capacity(1024 + (len(bundle) + 1048575) // 1048576)
    node = "k3d-" + lab.name + "-server-0"
    subprocess.run(
        ["docker", "exec", "-i", node, "ctr", "images", "import", "--local", "-"],
        input=bundle,
        check=True,
        timeout=480,
        stdout=subprocess.DEVNULL,
    )
    refs = subprocess.check_output(
        ["docker", "exec", node, "ctr", "images", "ls"], text=True, timeout=60
    )
    loaded = {
        fields[0]: fields[2] for line in refs.splitlines() if len(fields := line.split()) >= 3
    }
    for role, ref in references(manifest).items():
        if loaded.get(ref) != manifest["assets"][role]["digest"]:
            print("Imported keys", [k for k in loaded if "agentforge-" in k], flush=True)
            raise ValueError("Missing digest reference for " + role)
        print("Imported and verified", role, flush=True)


@contextmanager
def workspace(ingress: bool = False) -> Iterator[tuple[Lab, dict[str, Any], Path]]:
    key = Ed25519PrivateKey.generate()
    with TemporaryDirectory() as dest, local_registry() as reg:
        folder = Path(dest)
        signed = assemble(reg, folder, "local-acceptance", key, key.public_key(), lab=True)
        manifest = verify(
            signed,
            key.public_key(),
            "local-acceptance",
            signed["manifest"]["revision"],
            reg.namespace,
            lab=True,
        )
        bundle = image_bundle(reg, manifest)
        print("Verified OCI bundle bytes", len(bundle), flush=True)
        with cluster(ingress, oci_bytes=len(bundle)) as lab:
            import_storage(lab)
            load_images(lab, bundle, manifest)
            del bundle
            yield lab, manifest, folder / "agentforge.tgz"


def verified_chart(chart: Path, manifest: dict[str, Any]) -> None:
    if hashlib.sha256(chart.read_bytes()).hexdigest() != manifest["checksums"]["agentforge.tgz"]:
        raise ValueError("Altered chart")


def references(manifest: dict[str, Any]) -> dict[str, str]:
    return {
        k: manifest["assets"][k]["repository"] + "@" + manifest["assets"][k]["digest"]
        for k in TARGETS
    }


def inspect_pods(lab: Lab, ns: str, manifest: dict[str, Any], release: str = "forge") -> set[str]:
    expected = references(manifest)
    pods = json.loads(
        lab.kubectl(
            "get", "pods", "-l", "app.kubernetes.io/instance=" + release, "-o", "json", ns=ns
        )
    )["items"]
    seen = set()
    for pod in pods:
        if pod["metadata"].get("deletionTimestamp"):
            continue
        role = pod["metadata"]["labels"]["app.kubernetes.io/component"]
        entry = manifest["assets"][role]
        (container,) = pod["status"]["containerStatuses"]
        if pod["spec"]["containers"][0]["image"] != expected[role] or not any(
            s in container["imageID"] for s in [entry["digest"], entry["config"]]
        ):
            raise ValueError("Running image identity mismatch")
        if role != "migrate" and not container["ready"]:
            raise RuntimeError("Probe not ready")
        seen.add(role)
    return seen


def backup(lab: Lab, ns: str) -> str:
    data = lab.kubectl(
        "exec",
        "db",
        "--",
        "pg_dump",
        "-U",
        "forge",
        "--no-owner",
        "--no-privileges",
        "forge",
        ns=ns,
    )
    if "PostgreSQL database dump complete" not in data:
        raise RuntimeError("Invalid lab backup")
    filename = lab.folder / (ns + "-before.sql")
    filename.write_text(data, encoding="utf8")
    filename.chmod(0o600)
    return digest(filename.read_bytes())


def apply_candidate(
    lab: Lab,
    manifest: dict[str, Any],
    chart: Path,
    ns: str,
    *,
    release: str = "forge",
    fault: str = "",
    workers: int = 1,
    edge: bool = False,
) -> dict[str, Any]:
    verified_chart(chart, manifest)
    if manifest["mode"] != "lab" or fault not in ("", "migration", "probe"):
        raise PermissionError("Use disposable lab manifests only")
    values = {
        "profile": "lab",
        "labAuth": True,
        "images": references(manifest),
        "replicas": {"worker": workers},
    }
    if edge:
        values["edge"] = {
            "enabled": True,
            "publish": False,
            "host": "forge.invalid",
            "tlsSecret": "af-ingress",
        }
    location = lab.folder / (ns + "-" + release + ".json")
    location.write_bytes(encode(values))
    if fault == "migration":
        lab.kubectl(
            "patch",
            "secret",
            "af-migration",
            "--type=merge",
            "-p",
            json.dumps(
                {"stringData": {"database-url": "postgresql://unavailable@127.0.0.1:1/absent"}}
            ),
            ns=ns,
        )
    backup_ref = backup(lab, ns)
    args = [release, str(chart), "-f", str(location)]
    template = lab.helm("template", *args, ns=ns)
    lab.kubectl("apply", "--server-side", "--dry-run=server", "-f", "-", ns=ns, data=template)
    try:
        lab.helm(
            "upgrade",
            "--install",
            *args,
            "--timeout",
            "2m" if fault == "migration" else "5m",
            "--wait",
            "--wait-for-jobs",
            ns=ns,
        )
    except RuntimeError:
        if fault != "migration":
            raise
        job = json.loads(lab.kubectl("get", "job", "-o", "json", ns=ns))["items"]
        if len(job) != 1 or not job[0]["status"].get("failed"):
            raise RuntimeError("Expected migration failure") from None
        return {"status": "STOPPED", "fault": "migration", "traffic": False}
    if fault == "migration":
        raise AssertionError("Unexpected migration success")
    if fault == "probe":
        lab.kubectl(
            "patch",
            "deployment",
            release + "-api",
            "--type=json",
            "-p",
            '[{"op":"replace","path":"/spec/template/spec/containers/0/readinessProbe/httpGet/path","value":"/broken"}]',
            ns=ns,
        )
        try:
            lab.kubectl(
                "rollout", "status", "deployment/" + release + "-api", "--timeout=90s", ns=ns
            )
        except RuntimeError:
            events = json.loads(lab.kubectl("get", "events", "-o", "json", ns=ns))["items"]
            assert any(
                "Readiness probe failed" in e["message"] and "404" in e["message"] for e in events
            )
            return {"status": "STOPPED", "fault": "probe", "traffic": False}
        raise AssertionError("Unexpected probe success")
    seen = inspect_pods(lab, ns, manifest, release)
    assert {"web", "migrate", "api"} <= seen and ("worker" in seen) == (workers > 0)
    response = lab.kubectl(
        "exec",
        "deployment/" + release + "-api",
        "--",
        "python",
        "-c",
        """
import urllib.request as u,os,json
with u.urlopen('http://127.0.0.1:8100/version',timeout=5) as r:
    assert json.load(r)['version']==os.environ['AF_BUILD_VERSION']
    assert r.headers['X-AgentForge-Revision']==os.environ['AF_BUILD_REVISION']
with u.urlopen('http://127.0.0.1:8100/readyz',timeout=5) as r:
    assert r.status==200
print(os.environ['AF_BUILD_REVISION'])
""",
        ns=ns,
    )
    assert response == manifest["revision"]
    return {
        "status": "READY",
        "backup": backup_ref,
        "rendered": digest(template.encode()),
        "namespace": ns,
        "traffic": False,
        "manifest": digest(encode(manifest)),
    }
