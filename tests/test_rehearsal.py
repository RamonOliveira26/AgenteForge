from pathlib import Path
from typing import Any

import pytest
import release_github
from preflight import Configuration
from release_state import Conflict, Pending, Scope, drive


def test_publication_requires_matching_permissions_and_license(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    revision = "a" * 40
    identity = {"revision": revision, "manifest": "sha256:" + "b" * 64}
    cfg = Configuration(permissions={"publish_release": True})

    def verified(sha: str) -> dict[str, str]:
        assert sha == revision
        return {"visibility": "public"}

    monkeypatch.setattr(release_github, "checks", verified)
    monkeypatch.setenv("AF_APPROVED_VISIBILITY", "public")
    monkeypatch.setenv("AF_APPROVED_PUBLICATION", identity["manifest"])
    monkeypatch.setenv("AF_APPROVED_CONFIG_SHA256", cfg.fingerprint())
    with pytest.raises(Pending):
        release_github.allow(cfg, identity)
    authorized = cfg.model_copy(update={"license": "fixture only"})
    with pytest.raises(Pending):
        release_github.allow(authorized, identity)
    monkeypatch.setenv("AF_APPROVED_CONFIG_SHA256", authorized.fingerprint())
    release_github.allow(authorized, identity)
    with pytest.raises(Pending):
        release_github.allow(authorized, {**identity, "manifest": "sha256:" + "c" * 64})


def test_stale_scope_and_unexpected_digest_stop_before_write(tmp_path: Path) -> None:
    scope = Scope(tmp_path, "a" * 40, "rehearsal", "0" * 64)

    def refuse(name: str, identity: dict[str, Any]) -> None:
        raise AssertionError("Unexpected effect")

    def altered(name: str, identity: dict[str, Any]) -> dict[str, Any]:
        if name == "integrate":
            return identity
        return {**identity, "manifest": "sha256:" + ("b" if name == "artifacts" else "c") * 64}

    with pytest.raises(Conflict):
        drive(scope, altered, refuse, resume=False)
    with pytest.raises(Conflict):
        Scope(tmp_path, scope.revision, scope.mode, "f" * 64).read()
