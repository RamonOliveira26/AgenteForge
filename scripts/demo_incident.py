"""Two real OIDC user sessions and an independent publishing administrator."""

from check_identity import main
from check_storage import main as storage

if __name__ == "__main__":
    storage(approval=True)
    main("showcase.spec.ts")
