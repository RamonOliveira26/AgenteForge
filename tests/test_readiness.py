from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from packages.core.readiness import (
    RULES,
    VERSION,
    Evidence,
    Signed,
    Target,
    decision,
    payload,
    readiness,
)


def test_full_and_missing() -> None:
    key = Ed25519PrivateKey.generate()
    target = Target(environment="production", manifest="7" * 64, revision="a" * 40)
    now = datetime.now(UTC)

    def sign(name: str, **changes: Any) -> Signed:
        n, low, high = RULES[name]
        fields = dict(
            check=name,
            test_version=VERSION,
            scope="agentforge/production",
            samples=n,
            report_sha256="1" * 64,
            issued=now,
            expires=now + timedelta(hours=2),
            metrics={**low, **dict.fromkeys(high, 0.0)},
            **target.model_dump(),
        )
        item = Evidence.model_validate({**fields, **changes})
        return Signed(evidence=item, signature=key.sign(payload(item)).hex())

    rows = {name: sign(name) for name in RULES}

    def check() -> str:
        return decision(readiness(target, list(rows.values()), key.public_key(), now))

    assert check() == "PASS"
    for name in RULES:
        original = rows.pop(name)
        assert check() == "BLOCKED"
        for updates in (
            {"samples": 0},
            {"revision": "9" * 40},
            {"manifest": "8" * 64},
            {"issued": now - timedelta(days=2), "expires": now},
        ):
            rows[name] = sign(name, **updates)
            assert check() == "BLOCKED"
        rows[name] = original
    rows["isolation"] = sign(
        "isolation", metrics={**rows["isolation"].evidence.metrics, "cross_reads": 1}
    )
    assert check() == "FAIL"
    rows["isolation"].evidence.metrics["cross_reads"] = 0
    assert check() == "BLOCKED"
    rows["isolation"] = sign("isolation")
    rows["http"] = sign("http", metrics={**rows["http"].evidence.metrics, "errors": 0.01})
    assert check() == "FAIL"
    rows["http"] = sign("http")
    rows["local_multi"] = sign(
        "local_multi", metrics={**rows["local_multi"].evidence.metrics, "real": 0}
    )
    assert check() == "BLOCKED"
    rows["local_multi"] = sign(
        "local_multi", metrics={**rows["local_multi"].evidence.metrics, "abstention": 0, "real": 1}
    )
    assert check() == "FAIL"


def test_empty_lab() -> None:
    target = Target(environment="lab", manifest="7" * 64, revision="a" * 40)
    data = readiness(target, [], Ed25519PrivateKey.generate().public_key(), datetime.now(UTC))
    assert data["deployment"]["status"] == "NOT_APPLICABLE" and decision(data) == "BLOCKED"


def test_wrong_environment_and_bad_ratio() -> None:
    key = Ed25519PrivateKey.generate()
    target = Target(environment="staging", manifest="7" * 64, revision="a" * 40)
    now = datetime.now(UTC)
    item = Evidence(
        **target.model_dump(),
        check="simulation",
        issued=now,
        expires=now + timedelta(hours=1),
        samples=3,
        scope="agentforge/staging",
        metrics={"exact": 1.1},
        test_version=VERSION,
        report_sha256="5" * 64,
    )
    signed = Signed(evidence=item, signature=key.sign(payload(item)).hex())
    assert (
        readiness(target, [signed], key.public_key(), now)["simulation"]["reason"]
        == "invalid_ratio"
    )
    other = target.model_copy(update={"environment": "production"})
    assert (
        readiness(other, [signed], key.public_key(), now)["simulation"]["reason"] == "wrong_target"
    )
    assert (
        readiness(target, [signed, signed], key.public_key(), now)["integrity"]["status"]
        == "BLOCKED"
    )
