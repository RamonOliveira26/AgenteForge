import os
import subprocess
from pathlib import Path

import pytest
from history import audit, parse


@pytest.mark.parametrize("bad", ["duplicate", "missing", "empty", "two", "backwards"])
def test_history_rejects_corruption(tmp_path: Path, bad: str) -> None:
    def run(*args: str) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=git@example.invalid",
                "-c",
                "core.hooksPath=" + os.devnull,
                *args,
            ],
            cwd=tmp_path,
            env=env,
            check=True,
            capture_output=True,
        )

    run("init", "-q")
    p = tmp_path / "example"
    p.write_text("a")
    run("add", "example")
    run("commit", "-m", "one", "-m", "AgentForge-Step: 001")
    assert audit(tmp_path, 1)["count"] == 1
    if bad != "empty":
        p.write_text("b")
        run("add", "example")
        assert audit(tmp_path, 1, candidate=True)["candidate_diff"]
    trailer = {
        "duplicate": "001",
        "missing": "",
        "empty": "002",
        "two": "002\nAgentForge-Step: 002",
        "backwards": "003",
    }[bad]
    run(
        "commit",
        "--allow-empty",
        "-m",
        "two",
        "-m",
        "AgentForge-Step: " + trailer if trailer else "no step",
    )
    with pytest.raises(ValueError):
        audit(tmp_path, 2)


def test_parsing_step_ids() -> None:
    assert parse("099") == 99
    for value in ("000", "1", "101", "-1"):
        with pytest.raises(ValueError):
            parse(value)
