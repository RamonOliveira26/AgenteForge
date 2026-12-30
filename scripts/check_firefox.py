"""Disposable independent identity sessions for the second engine."""

import os

from check_identity import main

if __name__ == "__main__":
    os.environ["AF_BROWSER"] = "firefox"
    main(".*spec.ts")
