import pytest
from opentelemetry.sdk.trace import TracerProvider

from packages.core import tracing


@pytest.mark.parametrize("flags", ["01", "03"])
def test_parent_context(flags: str, monkeypatch: pytest.MonkeyPatch) -> None:
    tracer = TracerProvider().get_tracer("test")
    monkeypatch.setattr(tracing, "tracer", lambda: tracer)
    previous = "00-" + "a" * 32 + "-" + "b" * 16 + "-" + flags
    with tracing.span("queue.receive", previous):
        assert tracing.identifiers()["trace_id"] == "a" * 32
        assert tracing.identifiers()["span_id"] != "b" * 16
    assert tracing.parent() is None
