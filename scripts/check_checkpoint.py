"""Two independent Python invocations, sharing only PostgreSQL."""

import sys
from typing import TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from packages.core.runtime import Settings
from packages.storage.checkpoints import checkpoint_scope, thread


class State(TypedDict):
    visited: list[str]


def main() -> None:
    org, run, other = (UUID(arg) for arg in sys.argv[1:4])
    operation = sys.argv[4]
    config = Settings()
    if operation == "incompatible":
        try:
            with checkpoint_scope(config, org, run):
                raise AssertionError("Wrong checkpoint version accepted")
        except ValueError:
            return
    if operation == "denied":
        try:
            with checkpoint_scope(config, other, run):
                raise AssertionError("Wrong tenant accepted")
        except PermissionError:
            pass
        from packages.storage.lab import connect
        from packages.storage.scope import bind

        with connect(config) as db:
            bind(db, other)
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                from psycopg import sql

                assert not db.execute(
                    sql.SQL("SELECT 1 FROM forge_checkpoint.{} LIMIT 1").format(
                        sql.Identifier(table)
                    )
                ).fetchone()
        return

    def effect(state: State) -> State:
        if operation != "start":
            raise AssertionError("Confirmed step replayed")
        return State(visited=[*state["visited"], "first"])

    def finish(state: State) -> State:
        return State(visited=[*state["visited"], "last"])

    with checkpoint_scope(config, org, run) as (saver, params):
        builder = StateGraph(State)
        builder.add_node("first", effect)
        builder.add_node("last", finish)
        builder.add_edge(START, "first")
        builder.add_edge("first", "last")
        builder.add_edge("last", END)
        graph = builder.compile(checkpointer=saver, interrupt_before=["last"])
        if operation == "start":
            graph.invoke(State(visited=[]), params)
            assert graph.get_state(params).next == ("last",)
        else:
            assert graph.invoke(None, params)["visited"] == ["first", "last"]
            assert not graph.get_state(params).next
            assert saver.get(thread(other, run)) is None


if __name__ == "__main__":
    main()
