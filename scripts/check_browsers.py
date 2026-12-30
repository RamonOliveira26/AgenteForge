"""Repeat both browser engines against independent databases and a fixed incident seed."""

import os

from check_identity import main

if __name__ == "__main__":
    for repetition in (1, 2):
        for engine in ("firefox", "chromium"):
            print("Browser run", repetition, engine, flush=True)
            os.environ["AF_BROWSER"] = engine
            os.environ["AF_TEST_ROUND"] = str(repetition)
            main(".*spec.ts")
