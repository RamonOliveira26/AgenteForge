"""Small allowlist of OTLP traces. Payloads, exceptions and arbitrary headers are never exported."""

import json
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Literal

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

Stage = Literal[
    "api.admit",
    "api.replay",
    "outbox.publish",
    "queue.send",
    "queue.receive",
    "worker.attempt",
    "graph.execute",
    "model.generate",
    "tool.read",
    "tool.ticket",
    "graph.branch",
]
carrier = TraceContextTextMapPropagator()


@lru_cache(maxsize=1)
def tracer() -> trace.Tracer:
    service = os.getenv("AF_TRACE_SERVICE")
    if service not in {"api", "worker"}:
        return trace.NoOpTracer()
    provider = TracerProvider(resource=Resource({"service.name": "agentforge-" + service}))
    exporter = OTLPSpanExporter(endpoint="http://collector:4318/v1/traces", timeout=3)
    provider.add_span_processor(
        BatchSpanProcessor(
            exporter, schedule_delay_millis=500, max_queue_size=512, max_export_batch_size=64
        )
    )
    return provider.get_tracer("agentforge")


def parent() -> str | None:
    fields: dict[str, str] = {}
    carrier.inject(fields)
    return fields.get("traceparent")


def identifiers() -> dict[str, str]:
    active = trace.get_current_span().get_span_context()
    if not active.is_valid:
        return {}
    return {
        "trace_id": trace.format_trace_id(active.trace_id),
        "span_id": trace.format_span_id(active.span_id),
    }


@contextmanager
def span(
    stage: Stage,
    previous: str | None = None,
    *,
    age: float | None = None,
    attempt: int | None = None,
) -> Iterator[None]:
    upstream = None
    if previous and re.fullmatch(r"00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}", previous):
        upstream = carrier.extract({"traceparent": previous})
    with tracer().start_as_current_span(
        stage, context=upstream, record_exception=False, set_status_on_exception=False
    ) as current:
        if current.is_recording():
            if age is not None:
                current.set_attribute("queue.age_ms", max(age, 0.0))
            if attempt is not None:
                current.set_attribute("message.generation", attempt)
            print(json.dumps({"event": stage, **identifiers()}), flush=True)
        try:
            yield
        except Exception:
            current.set_status(trace.StatusCode.ERROR)
            raise
