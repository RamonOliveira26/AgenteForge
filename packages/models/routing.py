"""Policy first routing. Buffer until a complete response to avoid mixed generations."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from threading import Lock
from time import monotonic
from uuid import UUID, uuid4

from packages.core.instruments import provider
from packages.core.tracing import span
from packages.models.base import GenerationError, Provider, Request, Result, validate_profile

TRANSIENT = frozenset({"unavailable", "timeout", "capacity"})


@dataclass(frozen=True)
class Candidate:
    name: str
    provider: Provider
    model: str
    tenants: frozenset[UUID]
    tasks: frozenset[str]
    labels: frozenset[str]
    capabilities: frozenset[str]
    priority: int
    latency_s: float
    ceiling: Decimal
    remote: bool = False
    paid: bool = False


@dataclass(frozen=True)
class Policy:
    tenant: UUID
    task: str
    classification: str
    ceiling: Decimal
    profile: str
    allow_remote: bool = False
    allowed_fallbacks: frozenset[str] = TRANSIENT


@dataclass
class Attempt:
    provider: str
    id: UUID = field(default_factory=uuid4)
    reason: str = "eligible"
    elapsed: float = 0


@dataclass(frozen=True)
class Decision:
    result: Result
    attempts: tuple[Attempt, ...]


class RoutingError(GenerationError):
    def __init__(self, error: GenerationError, attempts: list[Attempt]) -> None:
        super().__init__(error.kind)
        self.attempts = tuple(attempts)


class Router:
    def __init__(
        self, candidates: Iterable[Candidate], clock: Callable[[], float] = monotonic
    ) -> None:
        self.options = sorted(
            candidates, key=lambda c: (c.priority, c.ceiling, c.latency_s, c.name)
        )
        self.clock = clock
        self.breakers: dict[tuple[UUID, str], float] = {}
        self.lock = Lock()

    def generate(
        self,
        policy: Policy,
        request: Request,
        *,
        reserve: Callable[[Candidate, UUID], None] | None = None,
        settle: Callable[[Candidate, UUID, Result | None], None] | None = None,
    ) -> Decision:
        attempts = []
        remaining = policy.ceiling
        failure = GenerationError("policy")
        for option in self.options:
            start = self.clock()
            attempt = Attempt(option.name)
            attempts.append(attempt)
            if (
                policy.tenant not in option.tenants
                or policy.task not in option.tasks
                or policy.classification not in option.labels
                or request.output not in option.capabilities
                or (option.remote and not policy.allow_remote)
                or option.ceiling < 0
                or option.ceiling > remaining
                or (option.paid and (not reserve or not settle or option.ceiling <= 0))
            ):
                attempt.reason = "policy"
                continue
            key = (policy.tenant, option.name)
            with self.lock:
                if self.breakers.get(key, 0) > start:
                    attempt.reason = "circuit_open"
                    failure = GenerationError("unavailable")
                    continue
            try:
                validate_profile(policy.profile, option.provider)
                request.remaining(start)
                if option.latency_s <= 0 or start + option.latency_s > request.deadline:
                    attempt.reason = "deadline"
                    failure = GenerationError("timeout")
                    continue
                if reserve:
                    reserve(option, attempt.id)
            except GenerationError as exc:
                attempt.reason = exc.kind
                raise RoutingError(exc, attempts) from None
            remaining -= option.ceiling
            result = None
            try:
                req = replace(request, model=option.model)
                req.remaining(self.clock())
                with span("model.generate"):
                    result = option.provider.generate(req)
                req.remaining(self.clock())
                attempt.reason = "selected"
                return Decision(result, tuple(attempts))
            except GenerationError as exc:
                failure = exc
                attempt.reason = exc.kind
                if exc.kind not in TRANSIENT or exc.kind not in policy.allowed_fallbacks:
                    raise RoutingError(exc, attempts) from None
                with self.lock:
                    self.breakers[key] = self.clock() + 30
            finally:
                attempt.elapsed = self.clock() - start
                provider.labels("ok" if result is not None else "error").observe(attempt.elapsed)
                if settle:
                    settle(option, attempt.id, result)
        raise RoutingError(failure, attempts)
