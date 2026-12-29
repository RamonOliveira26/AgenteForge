import logging
import signal
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Event
from types import FrameType

from apps.worker.investigation import tick as investigate
from packages.core.runtime import Settings, log, ready


@dataclass
class Worker:
    config: Settings
    stop: Event = field(default_factory=Event)

    def shutdown(self, signum: int, frame: FrameType | None) -> None:
        self.stop.set()

    def run(self, tick: Callable[[Settings], bool] = ready) -> None:
        log("worker", "started")
        previous = None
        try:
            while not self.stop.is_set():
                state = tick(self.config)
                if state != previous:
                    log("worker", "ready" if state else "unavailable")
                    previous = state
                self.stop.wait(2)
        finally:
            log("worker", "stopped")


def create_worker(config: Settings | None = None) -> Worker:
    return Worker(config or Settings())


def main() -> int:
    logging.basicConfig(format="%(message)s", level=logging.INFO)
    worker = create_worker()
    if sys.argv[1:] == ["--health"]:
        return 0 if ready(worker.config) else 1
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, worker.shutdown)
    worker.run(investigate)
    return 0


if __name__ == "__main__":
    sys.exit(main())
