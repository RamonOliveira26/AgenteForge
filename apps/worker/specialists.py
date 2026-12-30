"""Checkpoint both reviewers before joining their independent evidence IDs."""

import json
from typing import Any
from uuid import UUID, uuid5

from packages.core.content import minimal
from packages.core.coordinator import Branch, normalize, review, run_branch
from packages.core.execution import Payload, compile_plan
from packages.core.graph import Edge, Graph, Node
from packages.core.investigation import Report, Source
from packages.core.runtime import Settings
from packages.core.tracing import span
from packages.models.base import GenerationError, Usage
from packages.storage.checkpoints import checkpoint_scope
from packages.storage.controls import charge, limits_for
from packages.storage.scope import local_scope
from packages.storage.usage import Connection, record


def team(version: UUID) -> Graph:
    return Graph(
        nodes=(
            Node(name="coordinator", kind="source", inputs="evidence", outputs="evidence"),
            Node(
                name="logs",
                kind="agent",
                version=version,
                inputs="evidence",
                outputs="diagnosis",
                tools=("logs", "deployments"),
            ),
            Node(
                name="metrics",
                kind="agent",
                version=version,
                inputs="evidence",
                outputs="diagnosis",
                tools=("metrics",),
            ),
            Node(name="join_reviews", kind="join", inputs="diagnosis", outputs="reviews"),
            Node(
                name="reporter",
                kind="review",
                version=version,
                inputs="reviews",
                outputs="diagnosis",
            ),
        ),
        edges=tuple(
            Edge(source=a, target=b)
            for a, b in (
                ("coordinator", "logs"),
                ("coordinator", "metrics"),
                ("logs", "join_reviews"),
                ("metrics", "join_reviews"),
                ("join_reviews", "reporter"),
            )
        ),
        entry="coordinator",
        finish="reporter",
        step_limit=5,
    )


def collaborate(conn: Connection, config: Settings, run: dict[str, Any], version: UUID) -> Report:
    if config.inference == "ollama":
        raise GenerationError("policy")
    key = (run["tenant_id"], run["id"])
    graph = run.get("graph") or team(version)
    with local_scope(config) as ledger:
        charge(ledger,key,len(json.dumps(run['sources']).encode())+512,5,limits_for(ledger,key))
    evidence, conflicts = normalize(minimal([Source.model_validate(item) for item in run["sources"]]))

    @span("graph.branch")
    def execute(task: Node, values: list[Payload], iteration: int) -> Payload:
        if task.name in ("logs", "metrics"):
            with span("model.generate"):
                branch = run_branch("logs" if task.name == "logs" else "metrics", evidence)
            return {
                "name": branch.name,
                "citations": list(branch.citations),
                "missing": branch.missing,
            }
        if task.name != "reporter":
            raise ValueError("Unauthorized task")
        branches = tuple(
            Branch(item["name"], tuple(item["citations"]), None, item["missing"])
            for item in values[0]["reviews"]
        )
        checked = review(evidence, conflicts, branches)
        return {
            "report": checked.report.model_dump(),
            "gaps": list(checked.gaps),
            "conflicts": list(checked.conflicts),
        }

    with checkpoint_scope(config, *key, lease=run["lease"]) as (saver, params):
        params["max_concurrency"] = 2
        state = compile_plan(graph, execute, saver=saver, params=params)(
            {"sources": run["sources"]}
        )
    for name in ("logs", "metrics", "reporter"):
        data = state["steps"][name]["output"]
        source = (
            state["steps"]["join_reviews"]["output"]
            if name == "reporter"
            else [s.model_dump(mode="json") for s in evidence if s.id in data["citations"]]
        )
        usage = Usage(
            len(json.dumps(source)) // 4 + 1, len(json.dumps(data)) // 4 + 1, estimated=True
        )
        record(
            conn, *key, name, "rules", "simulation/rules-v1", uuid5(run["id"], name), usage, None
        )
    return Report.model_validate(state["steps"]["reporter"]["output"]["report"])
