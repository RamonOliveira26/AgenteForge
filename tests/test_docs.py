from pathlib import Path

import pytest
from check_docs import check, validate


def test_local_references() -> None:
    check()


@pytest.mark.parametrize(
    "broken",
    [
        "../private.txt",
        "http://example.org",
        "https://credentials@example.org/",
        "README.md#missing-anchor",
        "docs/not-present.md",
        "https://img.shields.io/fake",
    ],
)
def test_invalid_reference(broken: str) -> None:
    with pytest.raises(ValueError):
        validate(Path("README.md").resolve(), f"[broken]({broken})")


def test_separate_demo_volumes() -> None:
    from lab import project_name

    assert project_name("") == "agentforge-lab"
    assert project_name("second") == "agentforge-lab-second"
    for value in ["--help", "A B", "../prod", "a" * 25]:
        with pytest.raises(ValueError):
            project_name(value)
