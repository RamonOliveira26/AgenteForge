import os
from pathlib import Path

from lab_registry import issue, storage_options


def test_unprivileged_registry_can_read_owner_key(tmp_path: Path) -> None:
    issue(tmp_path)
    uid, gid = (
        (tmp_path.stat().st_uid, tmp_path.stat().st_gid) if os.name == "posix" else (1001, 1002)
    )
    assert storage_options(tmp_path, (uid, gid)) == [
        "--user",
        f"{uid}:{gid}",
        "-v",
        (tmp_path / "blobs").as_posix() + ":/var/lib/registry",
    ]
    if os.name == "posix":
        for name in ("blobs", "server.key"):
            state = (tmp_path / name).stat()
            assert state.st_uid == uid
            assert state.st_mode & 0o077 == 0
    assert storage_options(tmp_path, None) == ["-v", "/var/lib/registry"]
