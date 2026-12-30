"""Declarative DAG validation with a closed set of data and execution contracts."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
Port = Literal["evidence", "diagnosis", "reviews"]
Tool = Literal["metrics", "logs", "deployments", "procedures"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Node(Strict):
    name: Name
    kind: Literal["agent", "join", "source", "review"]
    version: UUID | None = None
    inputs: Port
    outputs: Port
    tools: tuple[Tool, ...] = ()
    max_iterations: int = Field(default=1, ge=1, le=3)

    @model_validator(mode="after")
    def ports(self) -> Self:
        expected = {
            "source": ("evidence", "evidence"),
            "join": ("diagnosis", "reviews"),
            "review": ("reviews", "diagnosis"),
            "agent": ("evidence", "diagnosis"),
        }
        if (self.inputs, self.outputs) != expected[self.kind]:
            raise ValueError("Invalid ports")
        if (self.kind in ("agent", "review")) != (self.version is not None):
            raise ValueError("Published revision required only for model nodes")
        if self.tools and not self.version:
            raise ValueError("No tools on control nodes")
        return self


class Edge(Strict):
    source: Name
    target: Name
    condition: Literal["always", "supported", "abstain"] = "always"


class Graph(Strict):
    nodes: tuple[Node, ...] = Field(min_length=1, max_length=32)
    edges: tuple[Edge, ...] = Field(max_length=96)
    entry: Name
    finish: Name
    step_limit: int = Field(default=32, ge=1, le=96)
    request_ticket: bool = False

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        nodes = {v.name: v for v in self.nodes}
        if len(nodes) != len(self.nodes) or self.entry not in nodes or self.finish not in nodes:
            raise ValueError("Invalid graph identity")
        if nodes[self.entry].inputs != "evidence" or nodes[self.finish].outputs != "diagnosis":
            raise ValueError("Invalid input or result")
        if sum(n.max_iterations for n in self.nodes) > self.step_limit:
            raise ValueError("Step ceiling")
        before: dict[str, set[str]] = {key: set() for key in nodes}
        after: dict[str, set[str]] = {key: set() for key in nodes}
        for edge in self.edges:
            a, b = edge.source, edge.target
            if a not in nodes or b not in nodes or nodes[a].outputs != nodes[b].inputs:
                raise ValueError("Incompatible edge")
            if edge.condition != "always" and nodes[a].outputs != "diagnosis":
                raise ValueError("Invalid condition")
            if b in after[a]:
                raise ValueError("Duplicate edge")
            after[a].add(b)
            before[b].add(a)
        if {k for k, v in before.items() if not v} != {self.entry}:
            raise ValueError("Unreachable node")
        if {k for k, v in after.items() if not v} != {self.finish}:
            raise ValueError("Disconnected result")
        ready = [self.entry]
        seen = set()
        while ready:
            name = ready.pop()
            seen.add(name)
            for child in after[name]:
                if len(before[child]) > 1 and nodes[child].kind != "join":
                    raise ValueError("Explicit join required")
                if before[child] <= seen:
                    ready.append(child)
        if seen != set(nodes):
            raise ValueError("Cycle detected")
        return self
