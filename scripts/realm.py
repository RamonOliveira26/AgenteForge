"""Generate a private, throwaway realm. Never put generated credentials in a build."""
import json
import secrets
from pathlib import Path
from uuid import uuid4

REALM = Path(".agentforge/identity/forge-realm.json")


def provision(path: Path = REALM) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    users = []
    for name in ("operator", "approver", "viewer", "admin","auditor"):
        users.append({
            "id": str(uuid4()), "username": name, "enabled": True,
            "firstName": "Lab", "lastName": name.title(),
            "email": f"{name}@example.invalid", "emailVerified": True,
            "credentials": [{"type": "password", "temporary": False,
                             "value": secrets.token_urlsafe(24)}],
        })
    realm = {
        "realm": "forge", "enabled": True, "sslRequired": "none",
        "registrationAllowed": False, "rememberMe": False,
        "clients": [{
            "clientId": "agentforge", "publicClient": True, "enabled": True,
            "standardFlowEnabled": True, "implicitFlowEnabled": False,
            "directAccessGrantsEnabled": False,
            "attributes": {"pkce.code.challenge.method": "S256"},
            "redirectUris": ["http://127.0.0.1:5173/api/v1/auth/callback"],
        }], "users": users,
    }
    with path.open("x", encoding="utf8") as file:
        json.dump(realm, file)


if __name__ == "__main__":
    provision()
