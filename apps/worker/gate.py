"""One independent LangGraph interruption per requested action."""

from typing import TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from packages.core.runtime import Settings
from packages.storage.checkpoints import checkpoint_scope
from packages.storage.leases import Lease


class Gate(TypedDict):
    digest: str
    decision: str


def gate(state: Gate) -> Gate:
    decision = interrupt(
        {"digest": state["digest"], "action": "request_reprocessing", "risk": "moderate"}
    )
    if decision not in ("approved", "denied", "expired", "invalid"):
        raise ValueError("Unknown approval decision")
    return Gate(digest=state["digest"], decision=str(decision))


def suspend(
    config: Settings, org: UUID, run: UUID, lease: Lease, digest: str, decision: str | None = None
) -> str:
    with checkpoint_scope(config, org, run, lease=lease) as (saver, params):
        params["configurable"]["thread_id"] += ":approval"
        builder = StateGraph(Gate)
        builder.add_node("decision_gate", gate)
        builder.add_edge(START, "decision_gate")
        builder.add_edge("decision_gate", END)
        graph = builder.compile(checkpointer=saver)
        current = graph.get_state(params)
        if not current.values:
            graph.invoke(Gate(digest=digest, decision="waiting"), params, durability="sync")
            current = graph.get_state(params)
        if current.values["digest"] != digest:
            raise ValueError("Changed action")
        if current.next and decision is not None:
            graph.invoke(Command(resume=decision), params, durability="sync")
            current = graph.get_state(params)
        return str(current.values["decision"])
