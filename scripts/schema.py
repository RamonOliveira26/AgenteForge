import argparse
import json
from pathlib import Path

from apps.api.main import create_app
from packages.core.runtime import Settings

OUTPUT = Path("docs/api/openapi.json")


def export() -> bytes:
    schema = create_app(Settings(profile="lab", local_demo=True, lab_oidc=True)).openapi()
    return (json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = export()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_bytes() != data:
            raise SystemExit("OpenAPI drift. Run python -m scripts.schema and review changes.")
        return
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    OUTPUT.write_bytes(data)


if __name__ == "__main__":
    main()
