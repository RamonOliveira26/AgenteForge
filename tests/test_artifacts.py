from typing import Any

import httpx
import pytest
from artifacts import COMPATIBILITY, REQUIRED_FILES, verify
from build_images import TARGETS, VERSION
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from oci import Registry, encode
from preflight import REPO


def test_identity_and_complete_subjects() -> None:
    secret = Ed25519PrivateKey.generate()
    pub = secret.public_key()
    origin = "ghcr.io/example"
    sha = "a" * 40
    assets = {
        k: {
            "name": "agentforge-" + k,
            "repository": origin + "/agentforge-" + k,
            "size": 1,
            "digest": "sha256:" + "2" * 64,
            "config": "sha256:" + "3" * 64,
        }
        for k in [*TARGETS, "chart", "evidence"]
    }
    body: dict[str, Any] = {
        "repository": REPO,
        "registry": origin,
        "issuer": "ci",
        "revision": sha,
        "mode": "release",
        "version": VERSION,
        "format": 1,
        "assets": assets,
        "checksums": dict.fromkeys(REQUIRED_FILES, "1" * 64),
        "compatibility": COMPATIBILITY,
    }

    def make() -> dict[str, Any]:
        return {"manifest": body, "signature": secret.sign(encode(body)).hex()}

    assert verify(make(), pub, "ci", sha, origin, lab=False) == body
    for field, wrong in (
        ("issuer", "untrusted"),
        ("mode", "lab"),
        ("registry", "bad"),
        ("revision", "f" * 40),
        ("repository", "another/project"),
        ("compatibility", {**COMPATIBILITY, "schema_min": "0001"}),
        ("checksums", dict.fromkeys(REQUIRED_FILES - {"worker.cdx.json"}, "1" * 64)),
        ("checksums", dict.fromkeys(REQUIRED_FILES - {"agentforge.tgz"}, "1" * 64)),
    ):
        previous = body[field]
        body[field] = wrong
        with pytest.raises(ValueError):
            verify(make(), pub, "ci", sha, origin, lab=False)
        body[field] = previous
    del assets["web"]
    with pytest.raises(ValueError):
        verify(make(), pub, "ci", sha, origin, lab=False)


def test_registry_credentials_cannot_follow_upload_redirect() -> None:
    def route(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "registry.invalid"
        if req.method == "HEAD":
            return httpx.Response(404)
        return httpx.Response(202, headers={"location": "https://other.invalid/upload"})

    with httpx.Client(transport=httpx.MockTransport(route)) as client, pytest.raises(ValueError):
        Registry(client, "registry.invalid/test").blob("api", "application/json", b"{}")
