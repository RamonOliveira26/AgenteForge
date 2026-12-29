from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from apps.api.auth import CLIENT, ISSUER, verify_id


def test_signed_identity_claims() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    keys = {"keys": [{**public, "kid": "lab", "use": "sig", "alg": "RS256"}]}
    now = datetime.now(UTC)
    claims = {"iss": ISSUER, "aud": CLIENT, "iat": now,
              "exp": now + timedelta(minutes=2), "sub": "demo", "nonce": "test"}

    def sign(**extra: Any) -> str:
        return jwt.encode({**claims, **extra}, key, algorithm="RS256", headers={"kid": "lab"})

    assert verify_id(sign(), keys, "test") == "demo"
    with pytest.raises(jwt.InvalidIssuerError):
        verify_id(sign(iss="https://example.invalid"), keys, "test")
    with pytest.raises(jwt.InvalidAudienceError):
        verify_id(sign(aud="other"), keys, "test")
    with pytest.raises(jwt.ExpiredSignatureError):
        verify_id(sign(exp=now - timedelta(seconds=30)), keys, "test")
    with pytest.raises(ValueError):
        verify_id(sign(), keys, "other")
