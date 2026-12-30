"""Upload an already built image via the OCI Distribution API. No rebuilds."""

import gzip
import json
import re
import tarfile
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from build_images import docker

MANIFEST = "application/vnd.oci.image.manifest.v1+json"
LAYER = "application/vnd.oci.image.layer.v1.tar+gzip"
CONFIG = "application/vnd.oci.image.config.v1+json"
CHART = "application/vnd.cncf.helm.chart.content.v1.tar+gzip"
HELM = "application/vnd.cncf.helm.config.v1+json"


def digest(data: bytes) -> str:
    return "sha256:" + sha256(data).hexdigest()


def encode(obj: Any) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def descriptor(kind: str, data: bytes) -> dict[str, Any]:
    return {"mediaType": kind, "digest": digest(data), "size": len(data)}


class Registry:
    def __init__(self, client: httpx.Client, namespace: str) -> None:
        if not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?/[a-z0-9_-]+(?:/[a-z0-9_-]+)*", namespace):
            raise ValueError("Invalid registry path")
        self.client = client
        self.namespace = namespace
        self.host, self.path = namespace.split("/", 1)

    def base(self, name: str) -> str:
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,60}", name):
            raise ValueError("Unexpected name")
        return "https://" + self.host + "/v2/" + self.path + "/" + name

    def blob(self, name: str, kind: str, data: bytes) -> dict[str, Any]:
        ref = descriptor(kind, data)
        url = self.base(name) + "/blobs/"
        state = self.client.head(url + ref["digest"])
        if state.status_code == 404:
            upload = self.client.post(url + "uploads/", content=b"")
            if upload.status_code != 202:
                raise ValueError("Cannot open upload")
            dest = urljoin(url, upload.headers["location"])
            loc = urlsplit(dest)
            if (
                loc.scheme != "https"
                or loc.netloc != self.host
                or not dest.startswith(url + "uploads/")
                or loc.fragment
            ):
                raise ValueError("Untrusted upload location")
            reply = self.client.put(
                dest + ("&" if loc.query else "?") + "digest=" + ref["digest"],
                content=data,
                headers={"Content-Type": "application/octet-stream"},
            )
            if (
                reply.status_code != 201
                or reply.headers.get("Docker-Content-Digest") != ref["digest"]
            ):
                raise ValueError("Upload digest mismatch")
        else:
            state.raise_for_status()
            if state.headers.get("Docker-Content-Digest") != ref["digest"]:
                raise ValueError("Existing layer mismatch")
        return ref

    def fetch(self, name: str, expected: str, blob: bool = False) -> bytes:
        if not re.fullmatch("sha256:[0-9a-f]{64}", expected):
            raise ValueError("Immutable digest required")
        prefix = "/blobs/" if blob else "/manifests/"
        response = self.client.get(
            self.base(name) + prefix + expected, headers={"Accept": "*/*" if blob else MANIFEST}
        )
        response.raise_for_status()
        if digest(response.content) != expected:
            raise ValueError("Registry digest mismatch")
        return response.content

    def publish(
        self,
        name: str,
        tag: str,
        config: dict[str, Any],
        layers: list[dict[str, Any]],
        revision: str,
    ) -> dict[str, Any]:
        if not re.fullmatch("[a-zA-Z0-9._-]{1,128}", tag):
            raise ValueError("Invalid reference")
        payload = encode(
            {
                "schemaVersion": 2,
                "mediaType": MANIFEST,
                "config": config,
                "layers": layers,
                "annotations": {"org.opencontainers.image.revision": revision},
            }
        )
        url = self.base(name) + "/manifests/" + tag
        state = self.client.head(url, headers={"Accept": MANIFEST})
        if state.status_code == 404:
            put = self.client.put(url, content=payload, headers={"Content-Type": MANIFEST})
            if put.status_code != 201:
                raise ValueError("Manifest rejected")
        elif state.status_code != 200 or state.headers.get("Docker-Content-Digest") != digest(
            payload
        ):
            raise ValueError("Tag already exists or is inaccessible")
        self.fetch(name, digest(payload))
        return {
            "name": name,
            "repository": self.namespace + "/" + name,
            "digest": digest(payload),
            "size": len(payload) + config["size"] + sum(item["size"] for item in layers),
            "config": config["digest"],
        }

    def image(self, role: str, source: str, revision: str) -> dict[str, Any]:
        name = "agentforge-" + role
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "image.tar"
            docker("image", "save", "-o", str(out), source)
            with tarfile.open(out) as archive:

                def read_entry(path: str) -> bytes:
                    file = archive.extractfile(path)
                    if not file:
                        raise ValueError("Missing image layer")
                    return file.read()

                (spec,) = json.loads(read_entry("manifest.json"))
                raw = read_entry(spec["Config"])
                config = json.loads(raw)
                if config["config"]["Labels"]["org.opencontainers.image.revision"] != revision:
                    raise ValueError("Mismatched revision")
                layers = []
                meta = self.blob(name, CONFIG, raw)
                for member, expected in zip(
                    spec["Layers"], config["rootfs"]["diff_ids"], strict=True
                ):
                    content = read_entry(member)
                    if content.startswith(b"\x1f\x8b"):
                        content = gzip.decompress(content)
                    if digest(content) != expected:
                        raise ValueError("Layer mismatch")
                    compressed = gzip.compress(content, compresslevel=2, mtime=0)
                    layers.append(self.blob(name, LAYER, compressed))
                return self.publish(name, revision, meta, layers, revision)
