"""All browser suites share one disposable identity-enabled deployment."""
from check_identity import main

if __name__ == "__main__":
    main(".*spec.ts")
