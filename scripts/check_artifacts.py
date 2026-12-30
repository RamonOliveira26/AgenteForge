"""Publish twice to one isolated registry. Only one build may happen."""

from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from artifacts import assemble, verify
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from lab_registry import local_registry
from oci import digest, encode
from tracking import atomic

if __name__ == "__main__":
    private = Ed25519PrivateKey.generate()
    trust = private.public_key()
    issuer = "disposable-builder"
    folder = Path(".agentforge/artifacts/lab")
    with local_registry() as reg:
        original = assemble(reg, folder, issuer, private, trust, lab=True)
        with patch("artifacts.build", side_effect=AssertionError("Rebuild")):
            reused = assemble(reg, folder / "readback", issuer, private, trust, lab=True)
        assert original == reused
        damaged = deepcopy(original)
        damaged["manifest"]["assets"]["worker"]["digest"] = "sha256:" + "1" * 64
        try:
            verify(
                damaged, trust, issuer, original["manifest"]["revision"], reg.namespace, lab=True
            )
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted modified digest")
        atomic(
            Path(".agentforge/evidence/086/registry.json"),
            {
                "mode": "lab",
                "manifest": digest(encode(original["manifest"])),
                "scope": "disposable",
                "builds": 1,
                "tamper_denied": True,
                "reused": True,
            },
        )
    print("Local registry mTLS, signed provenance, negative digest and verified reuse passed")
