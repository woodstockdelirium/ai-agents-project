"""Stage: the human approval gate. Written for this application in week 8,
from labs/week08/starter/graph.py.

One step is gated, the irreversible one: submitting a case (and, from week
9, posting an invoice). The gate is a one-node LangGraph whose node calls
`interrupt` with week 8's payload, checkpointed to SQLite, so the pause
survives the process and a SECOND process finishes it:

    python -m app.run --route request "The badge reader is broken."
        -> the gate pauses; the run ends "pending", nothing is submitted
    python -m app.graph pending
    python -m app.graph resume <thread> approve|reject|edit [field=value ...]

Unattended (batch mode, week 10) nobody is there to answer, so the gate
returns the timeout default decided in week 8 (DECISIONS.md, week 8, entry
4) immediately: do NOT submit, and keep the case for a person.

Week 8's rule holds in `_submit`: above the interrupt, read only.
"""

from __future__ import annotations

import json
import sys
import uuid
from typing import TypedDict

from project.trace import repo_root

DB = repo_root() / "artifacts" / "app_approvals.sqlite"
RECORDS = repo_root() / "artifacts" / "approvals"

# What an unanswered approval does after its timeout (week 8, entry 4).
TIMEOUT_VERDICT = "timeout"


class GateState(TypedDict):
    payload: dict
    verdict: str
    by: str
    arguments: dict
    submitted: bool


def _submit(state: GateState) -> dict:
    # Above the interrupt: read only. This node runs again from its first
    # line on resume, and anything written here would happen twice.
    from langgraph.types import interrupt
    decision = interrupt(state["payload"])

    verdict = decision.get("verdict", "reject")
    arguments = state["payload"].get("arguments", {})
    if verdict == "edit":
        arguments = {**arguments, **(decision.get("arguments") or {})}
    return {"verdict": verdict, "by": decision.get("by", "?"),
            "arguments": arguments,
            "submitted": verdict in ("approve", "edit")}


def _graph(saver):
    from langgraph.graph import END, START, StateGraph
    g = StateGraph(GateState)
    g.add_node("submit", _submit)
    g.add_edge(START, "submit")
    g.add_edge("submit", END)
    return g.compile(checkpointer=saver)


def _saver():
    from langgraph.checkpoint.sqlite import SqliteSaver
    DB.parent.mkdir(parents=True, exist_ok=True)
    return SqliteSaver.from_conn_string(str(DB))


def request_approval(payload: dict, unattended: bool = False) -> dict:
    """Ask a person before the irreversible step.

    Returns week 8's resume shape: verdict, by, and the arguments that
    would be submitted. "pending" means the run is paused at the gate and
    a person has to finish it from another process; nothing was submitted.
    """
    if unattended:
        return {"verdict": TIMEOUT_VERDICT,
                "by": "timeout default (unattended run, nobody to ask)",
                "arguments": payload.get("arguments", {})}

    thread = f"{payload.get('case_id', 'case')}-{uuid.uuid4().hex[:6]}"
    with _saver() as saver:
        _graph(saver).invoke(
            {"payload": payload, "verdict": "", "by": "", "arguments": {},
             "submitted": False},
            {"configurable": {"thread_id": thread}})
    return {"verdict": "pending",
            "by": f"waiting for a person: python -m app.graph resume "
                  f"{thread} approve|reject|edit",
            "arguments": payload.get("arguments", {}), "thread": thread}


def resume(thread: str, verdict: str, by: str,
           arguments: dict | None = None) -> dict:
    """Finish a paused approval from this (second) process."""
    from langgraph.types import Command
    with _saver() as saver:
        graph = _graph(saver)
        cfg = {"configurable": {"thread_id": thread}}
        if not graph.get_state(cfg).next:
            raise SystemExit(f"nothing is paused under {thread}")
        out = graph.invoke(Command(resume={"verdict": verdict, "by": by,
                                           "arguments": arguments or {}}),
                           cfg)
    record = {"thread": thread, "verdict": out["verdict"], "by": out["by"],
              "submitted": out["submitted"], "arguments": out["arguments"],
              "payload": out["payload"]}
    RECORDS.mkdir(parents=True, exist_ok=True)
    (RECORDS / f"{thread}.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return record


def pending() -> list[str]:
    """Threads paused at the gate."""
    import sqlite3
    if not DB.exists():
        return []
    with sqlite3.connect(DB) as conn:
        threads = [r[0] for r in conn.execute(
            "SELECT DISTINCT thread_id FROM checkpoints")]
    with _saver() as saver:
        graph = _graph(saver)
        return [t for t in threads
                if graph.get_state({"configurable": {"thread_id": t}}).next]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if args[:1] == ["pending"]:
        for t in pending():
            print(t)
    elif args[:1] == ["resume"] and len(args) >= 3:
        edits = dict(a.split("=", 1) for a in args[3:] if "=" in a)
        rec = resume(args[1], args[2], by="cli", arguments=edits or None)
        print(json.dumps(rec, indent=2, ensure_ascii=False))
    else:
        raise SystemExit("usage: python -m app.graph pending\n"
                         "       python -m app.graph resume <thread> "
                         "approve|reject|edit|timeout [field=value ...]")
