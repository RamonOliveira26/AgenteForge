import json
from hashlib import sha256
from pathlib import Path

import pytest
from release_github import materials
from versioning import ASSETS, check, surfaces, verify


def test_surfaces_and_notes() -> None:
    verify()
    versions = surfaces()
    info = json.loads(Path("release/metadata.json").read_bytes())
    notes = Path("release/notes.md").read_text(encoding="utf8")
    with pytest.raises(ValueError):
        check({**versions, "web": "1.1.0"}, info, notes)
    with pytest.raises(ValueError):
        check(versions, {**info, "publication": "public"}, notes)
    for mutation in [
        notes + "\npassword=" + "x" * 8,
        notes.replace("agentforge.tgz", "unknown.tgz"),
        notes.replace("## Upgrade", "## Missing"),
    ]:
        with pytest.raises(ValueError):
            check(versions, info, mutation)


def test_asset_list_agrees_with_release_builder(tmp_path: Path) -> None:
    manifest: dict[str, dict[str, str]] = {"checksums": {}}
    for name in ASSETS - {"SHA256SUMS"}:
        path = tmp_path / name
        path.write_text(name, encoding="utf8")
        manifest["checksums"][name] = sha256(path.read_bytes()).hexdigest()
    assert set(materials(tmp_path, manifest)) == ASSETS
    (tmp_path / "agentforge.tgz").unlink()
    with pytest.raises(FileNotFoundError):
        materials(tmp_path, manifest)
