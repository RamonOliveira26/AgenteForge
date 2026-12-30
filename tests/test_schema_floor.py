import pytest

from packages.core.runtime import supported_schema


@pytest.mark.parametrize(
    ("revision", "ok"),
    [("0031", False), ("0032", False), ("0033", True), ("32", False), ("old", False), (None, False)],
)
def test_floor(revision: str | None, ok: bool) -> None:
    assert supported_schema(revision) == ok
