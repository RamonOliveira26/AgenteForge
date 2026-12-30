"""Provider-independent text events with one explicit completion."""

import json
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from threading import Event
from time import monotonic
from typing import Literal, Protocol

Kind = Literal[
    "cancelled",
    "timeout",
    "invalid_json",
    "truncated",
    "unavailable",
    "authorization",
    "capacity",
    "policy",
    "invalid_request",
]
Finish = Literal["stop", "length", "filtered"]


class GenerationError(Exception):
    def __init__(self, kind: Kind) -> None:
        self.kind = kind
        super().__init__(kind)


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    estimated: bool = False

    def __post_init__(self) -> None:
        if min(self.input_tokens, self.output_tokens) < 0:
            raise ValueError("Negative usage")


@dataclass(frozen=True)
class Request:
    system: str
    user: str
    model: str
    deadline: float
    output: Literal["json", "text"] = "json"
    limit: int = 512
    temperature: float = 0.0
    cancel: Event = field(default_factory=Event)

    def remaining(self, now: float) -> float:
        if self.cancel.is_set():
            raise GenerationError("cancelled")
        if now >= self.deadline:
            raise GenerationError("timeout")
        if not self.model or not 1 <= self.limit <= 32768 or not 0 <= self.temperature <= 2:
            raise GenerationError("invalid_request")
        return self.deadline - now


@dataclass(frozen=True)
class Delta:
    text: str


@dataclass(frozen=True)
class Done:
    model: str
    finish: Finish
    usage: Usage | None


@dataclass(frozen=True)
class Result:
    text: str
    parsed: dict[str, object] | None
    done: Done
    elapsed: float


class Provider(Protocol):
    simulated: bool

    def stream(self, request: Request) -> Iterator[Delta | Result]: ...
    def generate(self, request: Request) -> Result: ...


class Adapter(ABC):
    simulated = False

    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self.clock = clock

    @abstractmethod
    def events(self, request: Request) -> Iterator[Delta | Done]: ...

    def stream(self, request: Request) -> Iterator[Delta | Result]:
        start = self.clock()
        request.remaining(start)
        segments = []
        total = 0
        for event in self.events(request):
            request.remaining(self.clock())
            if isinstance(event, Delta):
                total += len(event.text)
                if total > 1_048_576:
                    raise GenerationError("capacity")
                segments.append(event.text)
                yield event
                continue
            text = "".join(segments)
            data = None
            if request.output == "json":
                try:
                    data = json.loads(text)
                    if not isinstance(data, dict):
                        raise TypeError
                    json.dumps(data, allow_nan=False)
                except (ValueError, TypeError, RecursionError):
                    raise GenerationError("invalid_json") from None
            yield Result(text, data, event, self.clock() - start)
            return
        raise GenerationError("truncated")

    def generate(self, request: Request) -> Result:
        for event in self.stream(request):
            if isinstance(event, Result):
                return event
        raise GenerationError("truncated")


def validate_profile(profile: str, provider: Provider) -> None:
    if provider.simulated and profile not in {"test", "lab"}:
        raise GenerationError("policy")
