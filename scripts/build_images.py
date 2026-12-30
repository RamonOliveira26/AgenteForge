"""Build only from a narrow source tree. Preview IDs can never be Git revisions."""

import hashlib
import json
import subprocess
import tarfile
import tomllib
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Any

VERSION = str(
    tomllib.loads(Path("pyproject.toml").read_text(encoding="utf8"))["project"]["version"]
)

TARGETS = ("api", "worker", "migrate", "web")
ROOTS = ("apps/api", "apps/worker", "packages", "apps/web/src", "deploy/images")
EXACT = {
    "pyproject.toml",
    "uv.lock",
    "alembic.ini",
    "apps/web/index.html",
    "apps/web/pnpm-lock.yaml",
    "apps/web/package.json",
    "deploy/images/runtime.Dockerfile",
    "deploy/images/web.Dockerfile",
    "deploy/images/static.go",
    "deploy/images/static_test.go",
}


def allowed(name: str) -> bool:
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or str(p) != name:
        return False
    if name in EXACT:
        return True
    if name.startswith("apps/web/src/"):
        return p.suffix in {".ts", ".tsx", ".css"} and ".test." not in name
    return name.startswith(("apps/api/", "apps/worker/", "packages/")) and (
        p.name == "pyproject.toml" or p.suffix == ".py"
    )


def prepare(root: Path, release: bool) -> str:
    status = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=all"])
    if release and status:
        raise ValueError("Dirty build")
    ref = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    blobs: dict[str, bytes] = {}
    if release:
        import io

        with tarfile.open(
            fileobj=io.BytesIO(
                subprocess.check_output(["git", "archive", ref, "--", *ROOTS, *sorted(EXACT)])
            )
        ) as archive:
            for entry in archive:
                if entry.isfile() and allowed(entry.name):
                    content = archive.extractfile(entry)
                    assert content
                    blobs[entry.name] = content.read()
    raw = subprocess.check_output(
        [
            "git",
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "-z",
            "--",
            *ROOTS,
            *sorted(EXACT),
        ]
    )
    digest = hashlib.sha256()
    for name in sorted(set(raw.decode().split("\0"))):
        if not allowed(name):
            continue
        source = Path(name)
        if source.is_symlink() or not source.resolve().is_relative_to(Path.cwd()):
            raise ValueError("Unsafe build input")
        data = source.read_bytes()
        if release and data != blobs[name]:
            raise ValueError("Source differs from Git")
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    if not all((root / file).is_file() for file in EXACT):
        raise ValueError("Missing build input")
    if status:
        for item in sorted(Path("deploy/agentforge").rglob("*")):
            if item.is_file():
                if item.is_symlink() or not item.resolve().is_relative_to(Path.cwd()):
                    raise ValueError("Unsafe chart input")
                digest.update(
                    item.as_posix().encode() + b"\0" + hashlib.sha256(item.read_bytes()).digest()
                )
    return ref if not status else "preview-" + digest.hexdigest()


def docker(*args: str) -> str:
    return subprocess.check_output(
        ["docker", *args], text=True, encoding="utf8", timeout=300
    ).strip()


def audit_member(name: str, role: str) -> None:
    path = PurePosixPath(name)
    if (
        set(path.parts)
        & {".git", ".agentforge", "node_modules", "evals", "examples", ".env", "secrets"}
        or path.suffix in {".key", ".pfx"}
        or "Prompts_Codex" in name
    ):
        raise ValueError("Forbidden layer entry")
    if (
        name.startswith("srv/")
        and not name.startswith(("srv/.venv/", "srv/apps/", "srv/packages/"))
        and name != "srv/alembic.ini"
    ):
        raise ValueError("Unexpected application root")
    if role != "migrate" and name.startswith("srv/packages/storage/versions/"):
        raise ValueError("Migration leaked into service")
    if role == "web" and not (
        name in {"console", "www/index.html"}
        or (name.startswith("www/assets/") and path.suffix in {".svg", ".css", ".js", ".woff2"})
    ):
        raise ValueError("Unexpected static file")


def audit(tag: str, revision: str, role: str) -> dict[str, Any]:
    info = json.loads(docker("image", "inspect", tag))[0]
    cfg = info["Config"]
    labels = cfg["Labels"]
    if (
        cfg["User"] != "65532:65532"
        or labels["org.opencontainers.image.revision"] != revision
        or labels["org.opencontainers.image.version"] != VERSION
    ):
        raise ValueError("Incorrect OCI configuration")
    count = 0
    with TemporaryDirectory() as folder:
        archive = Path(folder) / "runtime.tar"
        docker("image", "save", "-o", str(archive), tag)
        with tarfile.open(archive) as bundle:
            manifest = bundle.extractfile("manifest.json")
            assert manifest
            layers = json.load(manifest)[0]["Layers"]
            if len(layers) != len(info["RootFS"]["Layers"]):
                raise ValueError("Layer inventory mismatch")
            for layer in layers:
                f = bundle.extractfile(layer)
                assert f
                with tarfile.open(fileobj=f, mode="r|*") as entries:
                    for entry in entries:
                        if entry.isdir():
                            continue
                        name = entry.name.removeprefix("./")
                        audit_member(name, role)
                        count += 1
    if not count:
        raise ValueError("Empty archive")
    return {
        "image": tag,
        "id": info["Id"],
        "layers": len(layers),
        "entries": count,
        "revision": revision,
        "role": role,
    }


def build(release: bool = False) -> dict[str, Any]:
    assets = {}
    with TemporaryDirectory() as folder:
        revision = prepare(Path(folder), release)
        for role in TARGETS:
            tag = "agentforge-" + role + ":" + revision
            recipe = "web" if role == "web" else "runtime"
            subprocess.run(
                [
                    "docker",
                    "build",
                    "--target",
                    role,
                    "--build-arg",
                    "REVISION=" + revision,
                    "--build-arg",
                    "VERSION=" + VERSION,
                    "-t",
                    tag,
                    "-f",
                    str(Path(folder) / "deploy/images" / (recipe + ".Dockerfile")),
                    folder,
                ],
                check=True,
                timeout=900,
            )
            assets[role] = audit(tag, revision, role)
            print(role, assets[role]["id"], assets[role]["entries"], flush=True)
    return assets
