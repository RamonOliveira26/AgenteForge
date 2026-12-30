"""Loopback-only server for model protocol tests."""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any

Handler = Callable[[str, dict[str, Any], str], tuple[int, str]]


@contextmanager
def serve(respond: Handler) -> Iterator[str]:
    class HTTP(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            n = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(n)) if n else {}
            code, body = respond(self.path, payload, self.headers.get("Authorization", ""))
            self.send_response(code)
            self.end_headers()
            self.wfile.write(body.encode())

        do_POST = do_GET

        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), HTTP) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=2)
