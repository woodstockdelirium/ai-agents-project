"""Block 4, completed. TODO 8. One variant per group.

    python 02_stretch.py --variant model --replay
    python 02_stretch.py --variant voting --replay

The written answers are at the bottom.
"""

from __future__ import annotations

import argparse
import collections
import time

from queries import QUERIES
from router import apply_policy, classify
from scoring import report, score_routes

from project.models import LARGE, SMALL
from project.trace import write_json

import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "compare_mod", Path(__file__).with_name("01_compare.py"))
_cmp = importlib.util.module_from_spec(_spec)
sys.modules["compare_mod"] = _cmp
_spec.loader.exec_module(_cmp)


# --------------------------------------------------------------------------
# TODO 8. One variant. Your instructor assigns you one.
# --------------------------------------------------------------------------

def variant_model(client) -> None:
    """Variant A. Same prompt, same queries, same policy. Only the model.

    Run the classifier over the twenty four queries on SMALL and on LARGE,
    score both, and report per route as counts.

    Report four things per model, not one:
      * route accuracy, and route accuracy excluding the ambiguous four
      * how often the evidence span came back verbatim
      * the minimum and maximum confidence, and how many distinct values
      * the resident memory, which is in project/models.py

    Predict which model wins before you run it, and write the prediction
    down. Then read the confidence range carefully. One of the two models
    tells you something about your threshold from TODO 3a that you cannot
    unsee.
    """
    from project.fixtures import ReplayClient
    from project.models import installed_models, server_is_up
    if not isinstance(client, ReplayClient):
        have = set(installed_models()) if server_is_up() else set()
        if LARGE.name not in have:
            print(f"{LARGE.name} is not installed on this machine, so the "
                  f"model variant cannot run live. Deferred.")
            return
    out = {}
    for spec in (SMALL, LARGE):
        decisions = [classify(client, q.text, spec.name)[0] for q in QUERIES]
        routed = [apply_policy(d, q.text) for d, q in zip(decisions, QUERIES)]
        s = score_routes(routed, QUERIES)
        print(report(s, spec.name))
        print(f"  resident memory (project/models.py): {spec.resident_gb} GB\n")
        out[spec.name] = {"hits": s.hits, "unambiguous": s.unambiguous_hits,
                          "evidence_ok": s.evidence_ok,
                          "confidences": s.confidences,
                          "per_route": s.per_route}
    write_json("artifacts/week03_stretch_model.json", out)


def variant_voting(client, k: int = 3) -> None:
    """Variant B. Classify k times at temperature 0.7, majority wins.

    Run sequentially rather than in threads. Your endpoint answers one
    request at a time, so a thread pool buys you nothing here, and finding
    that out is worth more than the speedup you expected.

    Score the majority result, but the number to report is not the accuracy.
    It is the set of queries where the k votes disagreed. Print it, and put
    it next to the list of ambiguous query ids.

    Then ask what that set is worth. Voting costs k times as much for a step
    that was already the cheap one, so as a way to decide it is a poor buy.
    As a way to detect something, it may be a very good one.
    """
    from project.fixtures import ReplayClient
    from router import Decision
    temperature = 0.7
    routed_all, split, rows = [], [], []
    tok = 0
    t0 = time.perf_counter()
    for q in QUERIES:
        votes = []
        for _ in range(k):
            d, meta = classify(client, q.text, temperature=temperature)
            tok += meta["prompt_tokens"] + meta["completion_tokens"]
            votes.append(d)
        routes = [d.route if d else None for d in votes]
        tally = collections.Counter(r for r in routes if r)
        top, n_top = tally.most_common(1)[0] if tally else (None, 0)
        if len(set(routes)) > 1:
            split.append(q.id)
        if n_top * 2 <= k:
            # No majority: hand the policy no valid decision, so it goes to
            # the safe default and is counted as invalid_decision.
            routed = apply_policy(None, q.text)
        else:
            # The majority route, its vote share as the confidence, and the
            # evidence of the first vote that chose it.
            first = next(d for d in votes if d and d.route == top)
            routed = apply_policy(Decision(route=top,
                                           confidence=n_top / k,
                                           evidence=first.evidence), q.text)
        routed_all.append(routed)
        rows.append({"id": q.id, "gold": q.route, "votes": routes,
                     "applied": routed.applied_route,
                     "confidences": [d.confidence if d else None
                                     for d in votes]})
        print(f"  {q.id} gold {q.route:<9} votes {routes} -> "
              f"{routed.applied_route}{'  AMBIG' if q.ambiguous else ''}",
              flush=True)
    secs = time.perf_counter() - t0

    s = score_routes(routed_all, QUERIES)
    print()
    print(report(s, f"voting k={k} at t={temperature}"))
    ambiguous = [q.id for q in QUERIES if q.ambiguous]
    print(f"\nsplit votes: {len(split)} queries {split}")
    print(f"ambiguous:   {len(ambiguous)} queries {ambiguous}")
    print(f"overlap:     {sorted(set(split) & set(ambiguous))}")
    print(f"cost: {k * len(QUERIES)} classifying calls, {tok} tokens, "
          f"{secs:.0f}s")
    write_json(f"artifacts/week03_stretch_voting"
               f"{'_replay' if isinstance(client, ReplayClient) else ''}.json",
               {"k": k, "temperature": temperature,
                "hits": s.hits, "total": s.total,
                "unambiguous": [s.unambiguous_hits, s.unambiguous_total],
                "per_route": s.per_route,
                "confusion": {f"{g}->{p}": n
                              for (g, p), n in s.confusion.items()},
                "split_votes": split, "ambiguous": ambiguous,
                "tokens": tok, "seconds": round(secs, 1), "rows": rows})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=("model", "voting"), required=True)
    ap.add_argument("--replay", action="store_true")
    args = ap.parse_args()

    client = _cmp.get_client(args.replay)
    if args.variant == "model":
        variant_model(client)
    else:
        variant_voting(client)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
