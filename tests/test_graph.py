from uuid import uuid4

import pytest
from pydantic import ValidationError

from packages.core.graph import Edge, Graph, Node

AGENT = Node(name="one", kind="agent", inputs="evidence", outputs="diagnosis", version=uuid4())
ENTRY = Node(name="input", kind="source", inputs="evidence", outputs="evidence")
JOIN = Node(name="merge", kind="join", inputs="diagnosis", outputs="reviews")
REVIEW = Node(name="review", kind="review", inputs="reviews", outputs="diagnosis", version=uuid4())


def test_single_and_join() -> None:
    assert Graph(nodes=(AGENT,), edges=(), entry="one", finish="one")
    nodes = (ENTRY, AGENT, AGENT.model_copy(update={"name": "two"}), JOIN, REVIEW)
    edges = tuple(
        Edge(source=a, target=b)
        for a, b in [
            ("input", "one"),
            ("input", "two"),
            ("one", "merge"),
            ("two", "merge"),
            ("merge", "review"),
        ]
    )
    g = Graph(nodes=nodes, edges=edges, entry="input", finish="review")
    assert Graph.model_validate_json(g.model_dump_json()) == g
    with pytest.raises(ValidationError):
        Graph(nodes=nodes, edges=edges[1:], entry="input", finish="review")
    with pytest.raises(ValidationError):
        Graph(
            nodes=nodes,
            edges=edges + (Edge(source="review", target="merge"),),
            entry="input",
            finish="review",
        )


@pytest.mark.parametrize(
    "patch",
    [
        {"kind": "shell"},
        {"outputs": "evidence"},
        {"tools": ["unrestricted"]},
        {"max_iterations": 4},
        {"version": None},
    ],
)
def test_reject_unknown(patch: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Node.model_validate({**AGENT.model_dump(), **patch})


def test_no_expressions() -> None:
    with pytest.raises(ValidationError):
        Edge.model_validate({"source": "one", "target": "two", "condition": "score > 0.3"})
