"""The pipeline as a graph, with one gated step. TODO 3 to 5.

Four nodes. Three of them execute automatically and one stops and asks a
human, and which one is a decision about consequence rather than about
confidence.
"""

from __future__ import annotations

import os
from typing import Annotated, TypedDict

from faults import ContractDrift, FaultPlan, ServerError
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from retry import StepPolicy, call_with_policy

import tools

from project.trace import repo_root

SIDE_EFFECT_LOG = repo_root() / "artifacts" / "week08_side_effect.log"


def append(a: list, b: list) -> list:
    return a + b


class CaseState(TypedDict):
    case_id: str
    topic: str
    passages: list[str]
    fee: dict
    draft: str
    submitted: bool
    decision: str
    degraded: bool
    missing: Annotated[list[str], append]
    events: Annotated[list[str], append]
    side_effects: Annotated[list[str], append]


SEARCH_POLICY = StepPolicy(attempts=3, base_delay=0.05, jitter=True,
                           max_elapsed=3.0, on_exhausted="degrade")
FEES_POLICY = StepPolicy(attempts=3, base_delay=0.05, jitter=True,
                         max_elapsed=3.0, on_exhausted="degrade")


def validate_fee(value) -> None:
    """TODO 4. Where contract drift is caught.

    Drift is the fault no retry fixes, because the call succeeded. The only
    thing that catches it is a check on the SHAPE of what came back, run on
    the success path. If you have no validation, a renamed field flows all
    the way to the answer and the run reports success.
    """
    # Not a dict at all ("<html>502 Bad Gateway</html>"): the upstream is
    # broken, which is transient, so it is reported as a server error and
    # the ladder may retry it.
    if not isinstance(value, dict):
        raise ServerError(f"malformed fee response: {str(value)[:40]!r}")
    # {} is the tool saying it has no fee for this topic. Not drift, and not
    # an error: price() records it as missing.
    if not value:
        return
    # A dict of the wrong shape is drift: the call succeeded and the
    # contract did not hold. Not retryable (retry.is_retryable).
    fee = value.get("fee_eur")
    if not isinstance(fee, (int, float)) or isinstance(fee, bool) or fee < 0:
        raise ContractDrift(f"fee contract broken: expected numeric fee_eur, "
                            f"got keys {sorted(value)}")
    if not isinstance(value.get("period"), str):
        raise ContractDrift(f"fee contract broken: no period in "
                            f"{sorted(value)}")


def validate_passages(value) -> None:
    """Search must return a list of strings. Anything else is a broken
    upstream (an HTML error page is not a passage), so it is retryable."""
    if not isinstance(value, list) or not all(isinstance(v, str)
                                              for v in value):
        raise ServerError(f"malformed search response: {str(value)[:40]!r}")


# --------------------------------------------------------------------------
# TODO 3. The nodes, each with its own policy.
# --------------------------------------------------------------------------

def gather(state: CaseState, plan: FaultPlan) -> dict:
    """TODO 3a. Search, with retries and a fallback.

    Three cases, and the middle one is the interesting one:

      the call failed after everything    -> degraded, say search is down
      the call SUCCEEDED and returned []  -> decide, and be able to defend it
      the call succeeded with passages    -> note if the fallback was used

    An empty result is not an error and it is not a success either. It is
    the tool saying it does not cover this. Treating it as a success is how
    a pipeline answers a question from nothing.

    Record what is absent in `missing` so `draft` can say it out loud, and
    append to `events` so the checkpoint has something to count.
    """
    topic = state["topic"]
    res = call_with_policy(tools.search, plan, topic, policy=SEARCH_POLICY,
                           fallback=tools.keyword_fallback,
                           validate=validate_passages)
    events = [f"search:{res.outcome}:x{res.tries}"]
    if not res.ok:
        return {"passages": [], "degraded": True,
                "missing": ["the handbook passage (search is unavailable)"],
                "events": events}
    if not res.value:
        # Empty is the tool saying the handbook does not cover this. It is
        # recorded as missing, never treated as an answer from nothing.
        return {"passages": [], "degraded": True,
                "missing": [f"a handbook passage about {topic} (the "
                            f"handbook does not cover it)"],
                "events": events + ["search:empty"]}
    out = {"passages": list(res.value), "events": events}
    if res.used_fallback:
        out["events"] = events + ["search:used-cached-fallback"]
    return out


def price(state: CaseState, plan: FaultPlan) -> dict:
    """TODO 3b. The fee lookup, passing `validate_fee` to the policy.

    This is the step contract drift hits. Without a validator the renamed
    field flows into the answer and the run reports success.
    """
    res = call_with_policy(tools.fees, plan, state["topic"],
                           policy=FEES_POLICY, validate=validate_fee)
    events = [f"fees:{res.outcome}:x{res.tries}"]
    drift = any(a.error and a.error.startswith("ContractDrift")
                for a in res.attempts)
    if not res.ok:
        why = ("the fee (the fee service changed its format)" if drift
               else "the fee (the fee service is unavailable)")
        return {"fee": {}, "degraded": True, "missing": [why],
                "events": events + (["fees:contract-drift"] if drift else [])}
    if not res.value:
        return {"fee": {}, "degraded": True,
                "missing": ["the fee (none is listed for this topic)"],
                "events": events + ["fees:empty"]}
    return {"fee": dict(res.value), "events": events}


def draft(state: CaseState) -> dict:
    """TODO 5. The goal predicate, and what a partial answer says.

    A degraded answer must name what is missing IN THE TEXT THE USER READS.
    An answer that quietly omits the fee is indistinguishable from one where
    there was no fee, and the reader has no way to know which they got.

    A degrade path that returns an empty string is technically graceful and
    completely useless.
    """
    parts = []
    if state.get("passages"):
        parts.append(" ".join(state["passages"]))
    fee = state.get("fee") or {}
    if fee:
        parts.append(f"The fee is {fee['fee_eur']:.2f} EUR per "
                     f"{fee['period']}.")
    if any("(cached)" in p for p in state.get("passages", [])):
        parts.append("This comes from a cached copy of the handbook.")
    missing = sorted(set(state.get("missing", [])))
    # The goal predicate: a complete answer has a passage AND a fee. Short of
    # that, the answer says what is missing in the text the resident reads.
    if missing:
        parts.append("Not available right now: " + "; ".join(missing)
                     + ". Please telephone the help desk on 4796-2222 to "
                       "confirm.")
    if not parts:
        parts.append("I could not find anything about this. Please "
                     "telephone the help desk on 4796-2222.")
    return {"draft": " ".join(parts), "degraded": bool(missing),
            "events": ["draft:" + ("partial" if missing else "complete")]}


def submit(state: CaseState) -> dict:
    """The gated step. Exactly one, chosen by consequence.

    Everything above the interrupt runs AGAIN on resume, because the node
    re-executes from its first line. Put nothing here that writes.

    And the part the state will not show you: the first execution never
    returns, so its return value is discarded while whatever it did to the
    outside world is not. A write above this line happens twice and appears
    once. `02_gate.py` demonstrates it.
    """
    # DEMONSTRATION ONLY, off unless W08_SIDE_EFFECT=1: a deliberate write
    # above the interrupt, to count how often it really happens (in the log
    # file) against how often the recorded state shows it. Breaks the rule
    # "above an interrupt, read only" on purpose.
    above: list[str] = []
    if os.environ.get("W08_SIDE_EFFECT") == "1":
        with SIDE_EFFECT_LOG.open("a", encoding="utf-8") as log:
            log.write(f"{state['case_id']} prepared above the interrupt\n")
        above = [f"PREPARED {state['case_id']} (above the interrupt)"]

    decision = interrupt({
        "action": "submit_case",
        "case_id": state["case_id"],
        # The exact arguments, not a summary the model wrote. The model
        # whose judgment you are checking would also be writing the account
        # of it.
        "arguments": {"topic": state["topic"], "fee": state.get("fee", {})},
        "evidence": state.get("passages", []),
        "degraded": state.get("degraded", False),
        "missing": sorted(set(state.get("missing", []))),
    })

    verdict = decision.get("verdict")
    if verdict == "approve":
        return {"submitted": True, "decision": "approve",
                "side_effects": above + [f"SUBMITTED {state['case_id']}"],
                "events": [f"gate:approve:{decision.get('by', '?')}"]}
    if verdict == "edit":
        edited = decision.get("arguments", {})
        return {"submitted": True, "decision": "edit",
                "fee": edited.get("fee", state.get("fee", {})),
                "side_effects": above + [
                    f"SUBMITTED {state['case_id']} (edited)"],
                "events": [f"gate:edit:{decision.get('by', '?')}"]}
    return {"submitted": False, "decision": verdict or "reject",
            "side_effects": above,
            "events": [f"gate:{verdict or 'reject'}:"
                       f"{decision.get('by', '?')}"]}


def build(plan: FaultPlan, saver):
    graph = StateGraph(CaseState)
    graph.add_node("gather", lambda s: gather(s, plan))
    graph.add_node("price", lambda s: price(s, plan))
    graph.add_node("draft", draft)
    graph.add_node("submit", submit)
    graph.add_edge(START, "gather")
    graph.add_edge("gather", "price")
    graph.add_edge("price", "draft")
    graph.add_edge("draft", "submit")
    graph.add_edge("submit", END)
    return graph.compile(checkpointer=saver)


def initial(case_id: str, topic: str) -> CaseState:
    return {"case_id": case_id, "topic": topic, "passages": [], "fee": {},
            "draft": "", "submitted": False, "decision": "",
            "degraded": False, "missing": [], "events": [],
            "side_effects": []}
