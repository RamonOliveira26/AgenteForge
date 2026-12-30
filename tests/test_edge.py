import ssl
from pathlib import Path

import pytest
from check_edge import HOST, cert
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ingress_lab import manifests

from apps.api.auth import trusted_origin


def test_disposable_ingress_scope() -> None:
    resources = manifests()
    for obj in resources:
        for rule in obj.get("rules", []):
            assert set(rule["verbs"]) == {"list", "watch", "get"}
            if obj["kind"] == "ClusterRole":
                assert "secrets" not in rule["resources"]
            else:
                assert obj["metadata"]["namespace"] == "forge"
    (deployment,) = [obj for obj in resources if obj["kind"] == "Deployment"]
    (controller,) = deployment["spec"]["template"]["spec"]["containers"]
    assert "@sha256:" in controller["image"]
    assert "--providers.kubernetesingress.namespaces=forge" in controller["args"]
    assert controller["securityContext"]["readOnlyRootFilesystem"]
    (service,) = [obj for obj in resources if obj["kind"] == "Service"]
    assert service["spec"]["type"] == "ClusterIP"


@pytest.mark.parametrize(
    "origin",
    [
        "http://anywhere.org",
        "https://anywhere.org/path",
        "https://person@host.org",
        "https://*.example.org",
        "https://foo.bar\n",
        "https://bad..example.org",
    ],
)
def test_origin_is_exact(origin: str) -> None:
    with pytest.raises(ValueError):
        trusted_origin(origin)
    assert trusted_origin("https://forge.invalid") == "https://forge.invalid"


def test_private_ca_and_hostname_across_two_leaf_keys(tmp_path: Path) -> None:
    issuer = Ed25519PrivateKey.generate()
    root = cert(issuer, issuer, True)
    pem = serialization.Encoding.PEM
    trust = ssl.create_default_context(cadata=root.public_bytes(pem).decode())

    def connect(host: str) -> bytes:
        key = Ed25519PrivateKey.generate()
        leaf = cert(key, issuer, False)
        chain = tmp_path / "chain.pem"
        chain.write_bytes(
            leaf.public_bytes(pem)
            + key.private_bytes(
                pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        try:
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(chain)
        finally:
            chain.unlink()
        to_client, to_server = ssl.MemoryBIO(), ssl.MemoryBIO()
        client = trust.wrap_bio(to_client, to_server, server_hostname=host)
        peer = server.wrap_bio(to_server, to_client, server_side=True)
        for _ in range(8):
            complete = True
            for side in (client, peer):
                try:
                    side.do_handshake()
                except ssl.SSLWantReadError:
                    complete = False
            if complete:
                observed = client.getpeercert(binary_form=True)
                assert observed and observed == leaf.public_bytes(serialization.Encoding.DER)
                return observed
        raise AssertionError("TLS handshake did not converge")

    assert connect(HOST) != connect(HOST)
    with pytest.raises(ssl.SSLCertVerificationError):
        connect("other.invalid")
