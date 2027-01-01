import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from preflight import (
    REPO,
    SECRETS,
    Configuration,
    Destination,
    Inspection,
    Models,
    Operations,
    evaluate,
    load,
)


def test_destinations(monkeypatch: pytest.MonkeyPatch) -> None:
    dest = Destination(
        context="isolated",
        namespace="af-prod",
        cluster_uid=str(uuid4()),
        url="https://forge.example.org",
        github_environment="production",
        oidc_issuer="https://access.example.org/realms/approved",
        secret_refs={k: "af-" + k for k in SECRETS},
    )
    cfg = Configuration(
        production=dest,
        registry="ghcr.io/owner",
        permissions={"deploy_production": True},
        models=Models(primary="local-reviewed"),
        operations=Operations(
            alert_receiver_ref="receiver",
            backup_target_ref="vault",
            monitoring_url="https://observe.example.org",
            postcheck_runner="runner",
        ),
    )
    observed = Inspection(
        cluster_uid=dest.cluster_uid,
        context=dest.context,
        namespace=dest.namespace,
        account="pipeline",
        host="forge.example.org",
        issuer=dest.oidc_issuer,
        registry=cfg.registry,
        bindings=dest.secret_refs,
        quota_ready=True,
        postgres_ready=True,
        redis_tls_ready=True,
        backup_ref="vault",
        verified_at=datetime.now(UTC),
        rto_s=900,
        rpo_s=60,
    )
    origin = "https://github.com/" + REPO + ".git"

    def valid(c: Configuration, i: Inspection = observed) -> bool:
        return bool(
            evaluate(c, "production", c.fingerprint(), "pipeline", origin, lambda *_: i)["status"]
            == "PASS"
        )

    assert valid(cfg)
    for field, new in [
        ("context", "k3d-unsafe"),
        ("namespace", "default"),
        ("url", "http://127.0.0.1"),
        ("secret_refs", {}),
        ("github_environment", "staging"),
    ]:
        assert not valid(
            cfg.model_copy(update={"production": dest.model_copy(update={field: new})})
        )
    for field, wrong in [
        ("context", "other"),
        ("host", "unauthorized.example.org"),
        ("account", "different"),
        ("cluster_uid", str(uuid4())),
        ("backup_ref", "old"),
        ("redis_tls_ready", False),
        ("quota_ready", False),
        ("rto_s", 1801),
        ("rpo_s", 901),
        ("verified_at", datetime.now(UTC) - timedelta(days=2)),
    ]:
        assert not valid(cfg, observed.model_copy(update={field: wrong}))
    assert not valid(cfg.model_copy(update={"staging": dest}))
    assert not valid(cfg.model_copy(update={"permissions": {}}))
    assert (
        evaluate(
            cfg,
            "production",
            "",
            "pipeline",
            origin,
            lambda *_: pytest.fail("unauthorized network"),
        )["status"]
        == "BLOCKED"
    )
    monkeypatch.setenv("AF_TARGETS_JSON", cfg.model_dump_json())
    assert load() == cfg
    for data in (
        {"invalid": True},
        {"permissions": {"deploy_production": "true"}},
        {"permissions": {"unknown": True}},
    ):
        monkeypatch.setenv("AF_TARGETS_JSON", json.dumps(data))
        with pytest.raises(ValueError):
            load()


def test_redacted_empty_report() -> None:
    result = evaluate(
        Configuration(), "staging", "", "", "secret-value", lambda *_: pytest.fail("absent target")
    )
    assert result["status"] == "BLOCKED" and "secret-value" not in json.dumps(result)
