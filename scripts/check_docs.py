"""Check local documentation links and the demo command surface."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = (
    "README.md",
    "README.pt-BR.md",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "SUPPORT.md",
    "SECURITY.md",
)


def validate(path: Path, body: str) -> None:
    if "shields.io" in body or "badge.svg" in body:
        raise ValueError("Unverified badge")
    for raw in re.findall(r"!?\[[^\]\n]*\]\(([^)\n]+)\)", body):
        link = urlsplit(raw)
        if link.scheme:
            if link.scheme == "https" and link.hostname and not link.username and not link.password:
                continue
            if link.scheme == "http" and link.hostname in {"localhost", "127.0.0.1"}:
                continue
            raise ValueError("Untrusted link scheme")
        if link.netloc or link.path.startswith(("/", "\\")):
            raise ValueError("Absolute link")
        target = (path.parent / unquote(link.path)).resolve() if link.path else path
        if not target.is_relative_to(ROOT) or not target.is_file():
            raise ValueError(f"Missing local file from {path.name}: {target.name}")
        if link.fragment:
            headings = re.findall(r"(?m)^#{1,6} (.+)$", target.read_text(encoding="utf8"))
            anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
            if unquote(link.fragment) not in anchors:
                raise ValueError(f"Missing anchor in {target.name}")


def check() -> None:
    commands = set()
    paths = [ROOT / x for x in DOCS] + sorted((ROOT / "docs").rglob("*.md"))
    for path in paths:
        body = path.read_text(encoding="utf8")
        validate(path, body)
        if path.parent == ROOT and path.name in DOCS[:2]:
            if "docs/project/console.png" not in body:
                raise ValueError("No demo screenshot")
            commands.add(tuple(re.findall(r"(?m)^(?:make |pnpm ).+$", body)))
    if commands != {
        (
            "make setup",
            "pnpm --dir apps/web exec playwright install chromium --only-shell",
            "make demo",
            "pnpm --dir apps/web dev",
        )
    }:
        raise ValueError("Quickstarts diverged")
    png = (ROOT / "docs/project/console.png").read_bytes()
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) < 10000:
        raise ValueError("Missing screenshot")
    print("Local links and quickstarts passed", len(paths), "documents")


if __name__ == "__main__":
    check()
