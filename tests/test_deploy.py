from pathlib import Path
from typing import Any

import pytest

import deploy


def test_unapproved_rollout_does_not_read_manifest_or_call_cluster(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AF_TARGETS_JSON", "{}")
    monkeypatch.setattr(deploy, "rollout", lambda *_: pytest.fail("deployment attempted"))
    with pytest.raises(PermissionError):
        deploy.stage(tmp_path / "missing")


def test_chart_tamper(tmp_path: Path) -> None:
    path = tmp_path / "chart.tgz"
    path.write_bytes(b"test")
    manifest: dict[str, Any] = {"checksums": {"agentforge.tgz": "0" * 64}}
    from rollout_lab import verified_chart

    with pytest.raises(ValueError):
        verified_chart(path, manifest)


def test_cluster_checks_actual_signed_archive_sizes(monkeypatch: pytest.MonkeyPatch) -> None:
    import kube_lab

    checked: list[int] = []

    def block(mib: int) -> None:
        checked.append(mib)
        raise OSError("Test capacity stop")

    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("AF_PROFILE", "lab")
    monkeypatch.setattr(kube_lab, "capacity", block)
    for size in (0, 170 * 1024**2 + 1):
        with pytest.raises(OSError, match="Test capacity stop"), kube_lab.cluster(oci_bytes=size):
            pytest.fail("Cluster creation should be blocked")
    assert checked == [2048, 1707]


def test_backup_waits_for_postgres_tcp_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    import kube_lab

    lab = Mock(spec=kube_lab.Lab)
    lab.ingress = False
    lab.kubectl.side_effect = [
        "created", "ready", "available", "10.42.0.2", "10.42.0.2 db", "10.42.0.3", "10.42.0.3 queue"
    ]
    monkeypatch.setattr(kube_lab, "capacity", lambda _: None)
    kube_lab.database(lab, "stage")
    assert [call.args[0] for call in lab.kubectl.call_args_list] == [
        "create", "wait", "wait", "get", "exec", "get", "exec"
    ]
    (db,) = (
        item
        for call in lab.apply.call_args_list
        for item in call.args
        if item["kind"] == "Pod" and item["metadata"]["name"] == "db"
    )
    cmd = db["spec"]["containers"][0]["readinessProbe"]["exec"]["command"]
    assert cmd[0] == "pg_isready" and cmd[cmd.index("-h") + 1] == "127.0.0.1"


def test_import_layout_shares_layers_and_rejects_mismatch() -> None:
    import io
    import json
    import tarfile
    from unittest.mock import Mock

    from build_images import TARGETS
    from oci import CONFIG, LAYER, Registry, descriptor, digest, encode
    from rollout_lab import image_bundle

    reg = Mock(spec=Registry)
    layer = b"shared"
    blobs = {digest(layer): layer}
    assets: dict[str, Any] = {}
    for role in TARGETS:
        cfg = encode({"role": role})
        data = encode({"config": descriptor(CONFIG, cfg), "layers": [descriptor(LAYER, layer)]})
        assets[role] = {
            "name": role,
            "repository": "lab/" + role,
            "digest": digest(data),
            "config": digest(cfg),
            "size": len(cfg) + len(data) + len(layer),
        }
        blobs[digest(data)] = data
        blobs[digest(cfg)] = cfg
    reg.fetch.side_effect = lambda name, key, blob=False: blobs[key]
    manifest = {"mode": "lab", "assets": assets}
    with tarfile.open(fileobj=io.BytesIO(image_bundle(reg, manifest))) as index:
        layout = index.extractfile("index.json")
        assert layout
        assert {
            row["annotations"]["io.containerd.image.name"] for row in json.load(layout)["manifests"]
        } == {asset["repository"] + "@" + asset["digest"] for asset in assets.values()}
        assert index.getnames().count("blobs/sha256/" + digest(layer)[7:]) == 1
        assert len(index.getnames()) == len(blobs) + 2
    blobs[digest(layer)] = b"forged"
    with pytest.raises(ValueError, match="integrity"):
        image_bundle(reg, manifest)
