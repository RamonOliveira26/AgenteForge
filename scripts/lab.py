"""Local, disposable lab. Never load a shell script as configuration."""
import argparse
import os
import re
import secrets
import socket
import subprocess
from pathlib import Path

from realm import provision

ENV = Path(".agentforge/lab.env")


def setup(path: Path = ENV) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    try:
        with path.open("x", encoding="ascii") as f:
            if os.name == "posix":
                path.chmod(0o600)
            for key in ("DB_PASSWORD", "QUEUE_PASSWORD", "APP_PASSWORD", "INVITE_SECRET"):
                f.write(f"{key}={secrets.token_hex(32)}\n")
    except FileExistsError:
        if not path.is_file():
            raise
        if not any(line.startswith("INVITE_SECRET=") for line in path.read_text().splitlines()):
            with path.open("a", encoding="ascii") as f:
                f.write(f"\nINVITE_SECRET={secrets.token_hex(32)}\n")
        if not any(line.startswith("APP_PASSWORD=") for line in path.read_text().splitlines()):
            with path.open("a", encoding="ascii") as f:
                f.write(f"\nAPP_PASSWORD={secrets.token_hex(32)}\n")


def project_name(instance: str) -> str:
    if not instance:
        return "agentforge-lab"
    if not re.fullmatch(r"[a-z0-9]{1,24}", instance):
        raise ValueError("Invalid AF_LAB_INSTANCE")
    return "agentforge-lab-" + instance


def verify_ports(project: str, port: str) -> None:
    if not re.fullmatch("[1-9][0-9]{3,4}", port) or int(port)>65535 or int(port) in (18180,5173):
        raise ValueError("LAB_API_PORT requires a distinct port from 1000 to 65535")
    for service, number in (("console",5173),("api",int(port)),("identity",18180)):
        try:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",number))
        except OSError as exc:
            if service!="console":
                own=subprocess.check_output([
                    "docker","ps","--filter","label=com.docker.compose.project="+project,
                    "--filter","label=com.docker.compose.service="+service,
                    "--format","{{.Ports}}"
                ],text=True)
                if f"127.0.0.1:{number}->" in own:
                    continue
            raise RuntimeError(
                f"{service} needs 127.0.0.1:{number}. Check make doctor and stop the conflicting demo or Vite before retrying."
            ) from exc


def compose(*args: str) -> None:
    if os.getenv("AF_PROFILE", "lab") != "lab":
        raise SystemExit("Lab profile required")
    env = {k: v for k, v in os.environ.items() if k not in
           {"DB_PASSWORD", "QUEUE_PASSWORD", "APP_PASSWORD", "INVITE_SECRET", "COMPOSE_FILE", "COMPOSE_PROJECT_NAME"}}
    extra = ["-f","ops/identity.yaml"] if os.getenv("AF_LAB_OIDC") == "true" else []
    env.pop("REALM_PATH", None)
    subprocess.run(["docker", "compose", "--env-file", str(ENV), "-f", "compose.yaml", *extra,
                    "-p", project_name(os.getenv("AF_LAB_INSTANCE", "")), *args], env=env, check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    actions = {"up": ["up", "-d", "--build", "--wait"], "down": ["down"],
               "logs": ["logs", "--tail=100"]}
    parser.add_argument("action", choices=["setup", "identity", *actions])
    args = parser.parse_args()
    if args.action in {"identity","up"}:
        verify_ports(project_name(os.getenv("AF_LAB_INSTANCE","")),os.getenv("LAB_API_PORT","8100"))
        provision()
        os.environ["AF_LAB_OIDC"] = "true"
        args.action = "up"
    if args.action == "down" and Path(".agentforge/identity/forge-realm.json").exists():
        os.environ["AF_LAB_OIDC"] = "true"
    if args.action == "setup":
        setup()
    else:
        if args.action == "up":
            compose("build", "api")
            compose("up", "-d", "--wait", "db", "queue")
            compose("run", "--rm", "migrate")
        compose(*actions[args.action])


if __name__ == "__main__":
    main()
