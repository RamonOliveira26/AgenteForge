"""Temporary loopback registry. Its ephemeral mTLS credentials never enter the release."""

import os
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx
from build_images import docker
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.x509.oid import NameOID
from kube_lab import capacity
from oci import Registry

IMAGE = "registry:3@sha256:b16f50434f3fc0f545c4b340b166b0d80f229c027859729bff1407396d006586"


def issue(root: Path) -> ssl.SSLContext:
    ca = Ed25519PrivateKey.generate()
    now = datetime.now(UTC)

    def subject(name: str) -> x509.Name:
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])

    for purpose in ("issuer", "client", "server"):
        key = ca if purpose == "issuer" else Ed25519PrivateKey.generate()
        builder = (
            x509.CertificateBuilder()
            .issuer_name(subject("issuer"))
            .subject_name(subject(purpose))
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(hours=6))
            .add_extension(
                x509.BasicConstraints(ca=purpose == "issuer", path_length=None), critical=True
            )
        )
        if purpose == "server":
            builder = builder.add_extension(
                x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]),
                critical=False,
            )
        if purpose != "issuer":
            keyfile = root / (purpose + ".key")
            keyfile.write_bytes(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            keyfile.chmod(0o600)
        (root / (purpose + ".crt")).write_bytes(
            builder.sign(ca, None).public_bytes(serialization.Encoding.PEM)
        )
    trust = ssl.create_default_context(cafile=str(root / "issuer.crt"))
    trust.load_cert_chain(root / "client.crt", root / "client.key")
    return trust


def storage_options(root: Path, owner: tuple[int, int] | None) -> list[str]:
    if owner is None:
        return ["-v", "/var/lib/registry"]
    # A Linux runner creates its TLS key with mode 0600. With all capabilities
    # dropped even container root cannot read a different user's private key.
    uid, gid = owner
    storage = root / "blobs"
    storage.mkdir(mode=0o700)
    return ["--user", f"{uid}:{gid}", "-v", storage.as_posix() + ":/var/lib/registry"]


@contextmanager
def local_registry() -> Iterator[Registry]:
    capacity(1400)
    with TemporaryDirectory() as folder:
        root = Path(folder)
        trust = issue(root)
        config = root / "registry.yml"
        config.write_text("""version: 0.1
log:
  level: error
storage:
  filesystem:
    rootdirectory: /var/lib/registry
http:
  addr: :5000
  tls:
    certificate: /run/server.crt
    key: /run/server.key
    clientcas: [/run/issuer.crt]
    clientauth: require-and-verify-client-cert
""")
        binds = [
            item
            for file in ("registry.yml", "server.crt", "server.key", "issuer.crt")
            for item in ("-v", (root / file).as_posix() + ":/run/" + file + ":ro")
        ]
        cid = docker(
            "run",
            "-d",
            "--rm",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--tmpfs",
            "/tmp",
            *storage_options(
                root, (root.stat().st_uid, root.stat().st_gid) if os.name == "posix" else None
            ),
            "--entrypoint",
            "/bin/registry",
            "-p",
            "127.0.0.1::5000",
            *binds,
            IMAGE,
            "serve",
            "/run/registry.yml",
        )
        try:
            host = docker("port", cid, "5000/tcp")
            if not host.startswith("127.0.0.1:"):
                raise ValueError("Registry must use loopback")
            with httpx.Client(
                verify=trust, trust_env=False, follow_redirects=False, timeout=90
            ) as client:
                end = monotonic() + 60
                while monotonic() < end:
                    try:
                        client.get("https://" + host + "/v2/").raise_for_status()
                        break
                    except httpx.HTTPError:
                        sleep(1)
                else:
                    raise TimeoutError("Registry startup")
                try:
                    with httpx.Client(
                        verify=ssl.create_default_context(cafile=str(root / "issuer.crt")),
                        trust_env=False,
                    ) as untrusted:
                        untrusted.get("https://" + host + "/v2/")
                except httpx.TransportError:
                    pass
                else:
                    raise ValueError("Registry did not require a client certificate")
                yield Registry(client, host + "/forge")
        finally:
            docker("stop", "-t", "5", cid)
