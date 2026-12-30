from uuid import uuid4

import pytest

from packages.core.execution import Payload, compile_plan, merge
from packages.core.graph import Graph, Node


def run(node: Node, values: list[Payload], iteration: int) -> Payload:
    if node.kind == "review":
        return {"finding": "ok", "sources": [v["node"] for v in values[0]["reviews"]]}
    return {"finding": "ok", "node": node.name, "n": values[0]["n"]}


def test_fork_and_join() -> None:
    version = uuid4()
    agent = {"inputs": "evidence", "outputs": "diagnosis", "version": version, "kind": "agent"}
    plan = Graph.model_validate(
        {
            "entry": "source",
            "finish": "end",
            "nodes": [
                {"name": "source", "inputs": "evidence", "outputs": "evidence", "kind": "source"},
                {**agent, "name": "b"},
                {**agent, "name": "a"},
                {"name": "join", "inputs": "diagnosis", "outputs": "reviews", "kind": "join"},
                {
                    "name": "end",
                    "inputs": "reviews",
                    "outputs": "diagnosis",
                    "kind": "review",
                    "version": version,
                },
            ],
            "edges": [
                {"source": a, "target": b}
                for a, b in [
                    ("source", "b"),
                    ("source", "a"),
                    ("a", "join"),
                    ("b", "join"),
                    ("join", "end"),
                ]
            ],
        }
    )
    execute = compile_plan(plan, run, clock=lambda: 1.0)
    first = execute({"n": 4})
    assert first == execute({"n": 4})
    assert first["steps"]["end"]["output"]["sources"] == ["a", "b"]
    with pytest.raises(ValueError):
        execute({"n": "a" * 300000})
    with pytest.raises(ValueError):
        merge({"node": {"n": 1}}, {"node": {"n": 2}})


def test_single_graph() -> None:
    node = Node(name="one", kind="agent", version=uuid4(), inputs="evidence", outputs="diagnosis")
    plan = Graph(nodes=(node,), edges=(), entry="one", finish="one")
    result = compile_plan(plan, run)({"n": 5})
    assert result["steps"]["one"]["output"] == run(node, [{"n": 5}], 0)
    invalid = plan.model_copy(update={"nodes": (node.model_copy(update={"kind": "unknown"}),)})
    with pytest.raises(ValueError):
        compile_plan(invalid, run)
