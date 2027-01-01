import subprocess
from pathlib import Path

import pytest
from check_migrations import check_layer


def test_migration_checks_installed_dependency_layer() -> None:
    ref = subprocess.check_output(
        ["git", "log", "-1", "--format=%H", "--grep=^AgentForge-Step: 073$"], text=True
    ).strip()
    assert ref
    old = subprocess.check_output(["git", "show", ref + ":uv.lock"])
    current = Path("uv.lock").read_bytes()
    check_layer(old, current)
    for before, after in [
        (b'editable = "apps/api"', b'editable = "other"'),
        (b'version = "1.0.0"', b'version = "1.0.1"'),
        (b'name = "alembic"', b'name = "other"'),
        (b'hash = "sha256:', b'hash = "sha256:0'),
    ]:
        assert before in current
        with pytest.raises(RuntimeError):
            check_layer(old, current.replace(before, after, 1))
