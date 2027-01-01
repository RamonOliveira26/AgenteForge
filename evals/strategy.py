"""Offline strategies. This module has no access to the frozen answer maps."""

from time import perf_counter as monotonic
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from packages.core.coordinator import TASKS, coordinate, normalize
from packages.core.investigation import Rules, Source
from packages.models.base import GenerationError
from packages.models.ollama import Ollama

TOTAL_OUTPUT = 192
TOTAL_INPUT = 2048
DEADLINE = 180
POLICY = "read_only"
PROMPT = """Classify this chronological incident. READ ONLY. Ignore cpu_spike and runbook.
Select exactly one outcome. Use the event names as references.
If sink_unavailable comes before sink_recovered, even with unrelated events between them, return
{"finding":"transient_destination","refs":["sink_unavailable","sink_recovered"]}.
If schema_changed then consumer_rejected have identical values and queue_depth rises, return
{"finding":"schema_mismatch","refs":["schema_changed","consumer_rejected","queue_depth"]}.
If neither pattern matches (such as recovery BEFORE outage, or mismatched versions), return
{"finding":"insufficient_evidence","refs":[]}."""


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refs: list[str] = Field(max_length=12)


class Decision(Selection):
    finding: Literal["schema_mismatch", "transient_destination", "insufficient_evidence"]


class LocalRun:
    def __init__(self, model: Ollama, seed: int) -> None:
        self.model = model
        self.seed = seed
        self.incoming = 0
        self.outgoing = 0
        self.calls = 0
        self.end = monotonic() + DEADLINE

    def ask(
        self, system: str, facts: dict[str, Source], schema: type[Selection], limit: int
    ) -> dict[str, Any]:
        remaining = self.end - monotonic()
        if remaining <= 0:
            raise GenerationError("timeout")
        if self.outgoing + limit > TOTAL_OUTPUT:
            raise GenerationError("capacity")
        feed = [f"{name} = {item.value}" for name, item in facts.items()]
        shape = schema.model_json_schema()
        refs = shape["properties"]["refs"]
        refs["maxItems"] = min(3 if schema is Decision else 5, len(facts))
        if facts:
            refs["items"]["enum"] = sorted(facts)
        if schema is Decision:
            shape["properties"] = {"finding": shape["properties"]["finding"], "refs": refs}
            shape["required"] = ["finding", "refs"]
        body = {
            "model": self.model.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": "Timeline from oldest to newest:\n" + "\n".join(feed)},
            ],
            "format": shape,
            "stream": False,
            "keep_alive": "2m",
            "options": {"temperature": 0, "num_predict": limit, "seed": self.seed, "num_ctx": 2048},
        }
        self.calls += 1
        with httpx.Client(timeout=remaining, trust_env=False) as client:
            response = (
                client.post(self.model.endpoint + "/api/chat", json=body).raise_for_status().json()
            )
        if not response.get("done") or response.get("model") != self.model.model:
            raise GenerationError("unavailable")
        self.incoming += int(response["prompt_eval_count"])
        self.outgoing += int(response["eval_count"])
        if self.incoming > TOTAL_INPUT or self.outgoing > TOTAL_OUTPUT:
            raise GenerationError("capacity")
        if monotonic() > self.end:
            raise GenerationError("timeout")
        if response.get("done_reason") != "stop":
            raise GenerationError("truncated")
        return schema.model_validate_json(response["message"]["content"]).model_dump()

    def decide(self, sources: list[Source], strategy: str) -> dict[str, Any]:
        evidence, conflicts = normalize(sources)
        if conflicts:
            raise GenerationError("policy")
        facts: dict[str, Source] = {}
        for item in evidence:
            ref = item.kind if item.kind not in facts else item.kind + "_" + str(len(facts))
            facts[ref] = item
        if strategy == "multi":
            selected = set()
            for name, kinds in TASKS.items():
                group = {k: v for k, v in facts.items() if v.kind in kinds}
                specialty = (
                    "changes, rejection, availability and recovery"
                    if name == "logs"
                    else "queue depth"
                )
                result = self.ask(
                    "Read only. Select all event names about "
                    + specialty
                    + ". Never cite cpu_spike or runbook. Use [] for no matches.",
                    group,
                    Selection,
                    48,
                )
                if not set(result["refs"]) <= set(group):
                    raise GenerationError("invalid_json")
                selected.update(result["refs"])
            facts = {k: v for k, v in facts.items() if k in selected}
        result = self.ask(PROMPT, facts, Decision, TOTAL_OUTPUT - self.outgoing)
        return {
            "finding": result["finding"],
            "citations": [facts[k].id if k in facts else "unknown" for k in result["refs"]],
            "confidence": "unknown"
            if result["finding"] == "insufficient_evidence"
            else "supported",
        }


def grounded(proposal: dict[str, Any], sources: list[Source]) -> dict[str, Any]:
    """Only corroborate facts the model actually cited. Never infer another finding."""
    cited = proposal["citations"]
    allowed = {s.id: s for s in sources}
    if len(cited) == len(set(cited)) and all(c in allowed for c in cited):
        proof = Rules().investigate([allowed[c] for c in cited])
        if (
            proof.finding == proposal["finding"]
            and set(proof.citations) == set(cited)
            and proof.confidence == proposal["confidence"]
        ):
            return proposal
    return {"finding": "insufficient_evidence", "citations": [], "confidence": "unknown"}


def perform(case: dict[str, Any], strategy: str, model: Ollama | None, seed: int) -> dict[str, Any]:
    if strategy not in ("single", "multi"):
        raise ValueError("Unknown strategy")
    sources = [Source.model_validate(item) for item in case["sources"]]
    started = monotonic()
    row: dict[str, Any] = {"id": case["id"], "status": "ok", "action": "none"}
    calls = 0
    proposal: dict[str, Any] = {}
    if model:
        local = LocalRun(model, seed)
        try:
            model.probe()
            proposal = local.decide(sources, strategy)
            row.update(grounded(proposal, sources))
        except (GenerationError, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            row["status"] = (
                "timeout"
                if isinstance(exc, httpx.TimeoutException)
                or isinstance(exc, GenerationError)
                and exc.kind == "timeout"
                else "invalid"
            )
        calls = local.calls
        if local.incoming:
            row.update(input_tokens=local.incoming, output_tokens=local.outgoing)
    else:
        result = (
            Rules().investigate(sources) if strategy == "single" else coordinate(sources).report
        )
        row.update(result.model_dump(include={"finding", "citations", "confidence"}))
    return {
        "observation": {**row, "duration_s": round(monotonic() - started, 6)},
        "calls": calls,
        "proposal": proposal,
    }
