"""Offline lab investigator. Input is an array of source records."""

import json
from collections.abc import Callable, Iterator
from random import Random
from time import monotonic
from typing import Literal

from pydantic import TypeAdapter

from packages.core.investigation import Rules, Source
from packages.models.base import Adapter, Delta, Done, GenerationError, Request, Usage

Fault = Literal["timeout", "truncated", "invalid_json", "missing_usage", "unavailable"]


class Deterministic(Adapter):
    simulated = True

    def __init__(
        self, *, seed: int = 0, clock: Callable[[], float] = monotonic, fault: Fault | None = None
    ) -> None:
        super().__init__(clock)
        self.seed = seed
        self.fault = fault

    def events(self, request: Request) -> Iterator[Delta | Done]:
        if self.fault in ("timeout", "unavailable"):
            raise GenerationError(self.fault)
        try:
            raw=json.loads(request.user)
            sources = TypeAdapter(list[Source]).validate_json(raw if isinstance(raw,str) else request.user)
        except ValueError:
            raise GenerationError("invalid_request") from None
        report = Rules().investigate(sources)
        text = report.model_dump_json(exclude={"mode"}) if request.output == "json" else report.finding
        if self.fault == "invalid_json":
            text = "{"
        width = Random(self.seed).randint(4, 16)
        if len(text) > request.limit * 4:
            raise GenerationError("capacity")
        for offset in range(0, len(text), width):
            yield Delta(text[offset : offset + width])
        if self.fault == "truncated":
            return
        usage = (
            None
            if self.fault == "missing_usage"
            else Usage(
                (len(request.system + request.user) + 3) // 4, (len(text) + 3) // 4, estimated=True
            )
        )
        yield Done("simulation/rules-v1", "stop", usage)
