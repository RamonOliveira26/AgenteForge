import pytest
from build_images import allowed, audit_member


@pytest.mark.parametrize(
    "path",
    [
        ".agentforge/book.md",
        "examples/incidents/lab.json",
        "apps/api/.env",
        "apps/web/src/client.test.ts",
        "packages/../outside.py",
        "evals/score.py",
        "apps/api/keys.pem",
        "apps/web/node_modules/entry.js",
    ],
)
def test_input_restrictions(path: str) -> None:
    assert not allowed(path)
    assert allowed("apps/api/main.py") and allowed("apps/web/src/main.tsx")


@pytest.mark.parametrize(
    "path",
    [
        "srv/.env",
        "srv/answers.json",
        "srv/packages/storage/versions/0001.py",
        "srv/evals/data.json",
    ],
)
def test_hidden_runtime_files(path: str) -> None:
    with pytest.raises(ValueError):
        audit_member(path, "api")
    with pytest.raises(ValueError):
        audit_member("www/client.map", "web")
    audit_member("srv/packages/storage/versions/0001.py", "migrate")
