"""Local credential mount. Synthetic consumer accepts both references during handoff."""

import secrets
from pathlib import Path
from uuid import UUID


def rotate_provider(root: Path, org: UUID) -> None:
    from packages.core.credentials import Resolver, SecretRef

    mount = root / "providers"
    scope = mount / str(org) / "inference"
    scope.mkdir(mode=0o700, parents=True)
    refs = [SecretRef(org, "inference", s) for s in ("primary", "candidate")]
    reader = Resolver(mount)
    for ref in refs:
        with (scope / ref.name).open("x") as file:
            file.write(secrets.token_urlsafe(48))
        (scope / ref.name).chmod(0o600)
    before, after = (reader.read(ref, org, "inference") for ref in refs)
    assert before != after
    pointer = scope / "active"
    pointer.write_text(refs[0].name)

    def resolve() -> str:
        key = SecretRef(org, "inference", pointer.read_text())
        return reader.read(key, org, "inference").get_secret_value()

    assert resolve() == before.get_secret_value()
    other = scope / "next"
    other.write_text(refs[1].name)
    other.replace(pointer)
    assert resolve() == after.get_secret_value()
    (scope / refs[0].name).unlink()
    try:
        reader.read(refs[0], org, "inference")
    except PermissionError:
        pass
    else:
        raise AssertionError("Retired credential still available")
