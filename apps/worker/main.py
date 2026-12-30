import logging
import os
import signal
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from types import FrameType

from packages.core.instruments import serve
from packages.core.runtime import Settings, log, ready


@dataclass
class Worker:
    config: Settings
    stop: Event = field(default_factory=Event)
    heartbeat: Path | None = None

    def shutdown(self, signum: int, frame: FrameType | None) -> None:
        self.stop.set()

    def run(self, tick: Callable[[Settings], bool] = ready) -> None:
        log("worker", "started")
        previous = None
        try:
            while not self.stop.is_set():
                state = tick(self.config)
                if self.heartbeat:
                    if state:
                        self.heartbeat.touch()
                    else:
                        self.heartbeat.unlink(missing_ok=True)
                if state != previous:
                    log("worker", "ready" if state else "unavailable")
                    previous = state
                self.stop.wait(2)
        finally:
            if self.heartbeat:
                self.heartbeat.unlink(missing_ok=True)
            log("worker", "stopped")


def create_worker(config: Settings | None = None) -> Worker:
    return Worker(config or Settings())


def main() -> int:
    logging.basicConfig(format="%(message)s", level=logging.INFO)
    worker = create_worker()
    if sys.argv[1:] == ["--health"]:
        return 0 if ready(worker.config) else 1
    from apps.worker.investigation import tick as investigate

    if os.getenv("AF_WORKER_HEARTBEAT") == "1" or (
        os.getenv("AF_LAB_HEARTBEAT") == "1" and worker.config.profile == "lab"
    ):
        worker.heartbeat = Path("/tmp/agentforge-worker-ready")
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, worker.shutdown)
    serve("worker")
    worker.run(investigate)
    return 0


if __name__ == "__main__":
    sys.exit(main())
