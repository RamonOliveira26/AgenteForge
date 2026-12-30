"""Compile validated DAGs into LangGraph with deterministic branch aggregation."""

import json
from collections.abc import Callable
from time import time
from typing import Annotated, Any, TypedDict

from langchain_core.runnables import RunnableConfig, RunnableLambda
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from packages.core.graph import Graph, Node

LIMIT = 262144
Payload = dict[str, Any]
Execute = Callable[[Node, list[Payload], int], Payload]


def bounded(data: object) -> None:
    if len(json.dumps(data, allow_nan=False, sort_keys=True).encode()) > LIMIT:
        raise ValueError("State exceeds bound")


def merge(left: dict[str, Payload], right: dict[str, Payload]) -> dict[str, Payload]:
    for key in left.keys() & right.keys():
        if left[key] != right[key]:
            raise ValueError("Conflicting branch result")
    result = dict(sorted({**left, **right}.items()))
    bounded(result)
    return result


class State(TypedDict):
    data: Payload
    steps: Annotated[dict[str, Payload], merge]


def compile_plan(
    graph: Graph, invoke: Execute, clock: Callable[[], float] = time, *, saver: BaseCheckpointSaver[Any]|None=None, params: RunnableConfig|None=None
) -> Callable[[Payload], State]:
    plan = Graph.model_validate(graph.model_dump())
    builder = StateGraph(State)

    def task(node: Node) -> Callable[[State], dict[str, dict[str, Payload]]]:
        def run(state: State) -> dict[str, dict[str, Payload]]:
            inputs = [state["data"]] if node.name == plan.entry else []
            for edge in sorted(plan.edges, key=lambda e: e.source):
                if edge.target != node.name:
                    continue
                parent = state["steps"][edge.source]
                if parent["skipped"]:
                    continue
                item = parent["output"]
                abstain = item.get("finding") == "insufficient_evidence"
                if edge.condition == "always" or (edge.condition == "abstain") == abstain:
                    inputs.append(item)
            output: Payload = {}
            iterations = 0
            if inputs:
                for index in range(node.max_iterations):
                    iterations += 1
                    if node.kind == "source":
                        output = dict(inputs[0])
                    elif node.kind == "join":
                        output = {"reviews": inputs}
                    else:
                        output = dict(invoke(node, inputs, index))
                    bounded(output)
                    if not output.pop("_repeat", False):
                        break
                    inputs = [output]
                else:
                    raise ValueError("Iteration budget exhausted")
            result = {
                "node": node.name,
                "output": output,
                "skipped": not inputs,
                "iterations": iterations,
                "completed": clock(),
            }
            return {"steps": {node.name: result}}

        return run

    for node in plan.nodes:
        builder.add_node(node.name, RunnableLambda(task(node)))
    builder.add_edge(START, plan.entry)
    for node in plan.nodes:
        parents = sorted(e.source for e in plan.edges if e.target == node.name)
        if parents:
            builder.add_edge(parents, node.name)
    builder.add_edge(plan.finish, END)
    compiled = builder.compile(checkpointer=saver)

    def execute(data: Payload) -> State:
        bounded(data)
        initial: State = {"data": data, "steps": {}}
        options: RunnableConfig = params.copy() if params else {}
        options["recursion_limit"]=plan.step_limit+2
        previous=compiled.get_state(options) if saver else None
        if previous and previous.values:
            if previous.values.get("data")!=data:
                raise ValueError("Checkpoint input differs")
            if not previous.next:
                completed=previous.values["steps"]
                if plan.finish not in completed or completed[plan.finish]["skipped"]:
                    raise ValueError("Invalid completed checkpoint")
                return State(data=data,steps=completed)
            outcome=compiled.invoke(None,config=options,durability="sync")
        else:
            outcome=compiled.invoke(initial,config=options,durability="sync" if saver else None)
        steps = outcome["steps"]
        if steps[plan.finish]["skipped"]:
            raise ValueError("No terminal result")
        return State(data=data, steps=steps)

    return execute
