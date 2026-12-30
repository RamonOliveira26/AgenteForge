import pytest

from packages.models.base import Delta, GenerationError, Provider, Request, Result, validate_profile
from packages.models.deterministic import Deterministic, Fault


def consume(provider: Provider, req: Request, streaming: bool) -> Result:
    if streaming:
        events = list(provider.stream(req))
        assert isinstance(events[-1], Result)
        assert events[-1].text == "".join(e.text for e in events if isinstance(e, Delta))
        return events[-1]
    return provider.generate(req)


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize(
    "fault", [None, "timeout", "invalid_json", "missing_usage", "truncated", "unavailable"]
)
def test_contract(stream: bool, fault: Fault | None) -> None:
    provider = Deterministic(clock=lambda: 1.0, seed=42, fault=fault)
    req = Request("review", "[]", "lab", 2.0)
    if fault not in (None, "missing_usage"):
        with pytest.raises(GenerationError, match=fault):
            consume(provider, req, stream)
    else:
        result = consume(provider, req, stream)
        assert result.parsed and result.parsed["finding"] == "insufficient_evidence"
        assert (result.done.usage is None) == (fault == "missing_usage")
        assert result.elapsed == 0
    req.cancel.set()
    with pytest.raises(GenerationError, match="cancelled"):
        consume(provider, req, stream)


def test_interrupt_and_profile() -> None:
    provider = Deterministic(clock=lambda: 1.0)
    req = Request("review", "[]", "lab", 2.0)
    items = provider.stream(req)
    assert isinstance(next(items), Delta)
    req.cancel.set()
    with pytest.raises(GenerationError, match="cancelled"):
        next(items)
    with pytest.raises(GenerationError, match="timeout"):
        provider.generate(Request("review", "[]", "lab", 0))
    with pytest.raises(GenerationError, match="policy"):
        validate_profile("production", provider)
