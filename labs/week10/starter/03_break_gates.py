"""Break every gate on purpose and show the failure message.

    python 03_break_gates.py

A gate you have never seen fail is not a gate. Each case below feeds one
gate data that a healthy system must never produce (or sets the judge
threshold to 0.15, the demonstrator's question), calls the gate, and
expects an AssertionError. Nothing on disk is changed.
"""

from __future__ import annotations

import copy
import sys

import judge as J
import test_harness as H

sys.stdout.reconfigure(encoding="utf-8")
GOOD = list(H.TRACES)


def app_failure(i: int) -> dict:
    """An instrumented application run that failed and flagged nothing."""
    t = copy.deepcopy(next(t for t in GOOD
                           if (t.get("notes") or {}).get("source") == "app"))
    t["trace_id"] = f"broken-{i}"
    t["outcome"] = "error"
    t["steps"] = [dict(s, ok=True) for s in t["steps"]]
    t["notes"] = {"source": "app", "flags_version": 1}
    return t


def no_run_date() -> dict:
    t = copy.deepcopy(GOOD[0])
    t["conditions"]["run_date"] = ""
    return t


def second_spelling() -> dict:
    t = copy.deepcopy(next(t for t in GOOD if t["week"] == 2))
    t["conditions"]["settings"] = {"promptVersion": "v2", "variant": "x"}
    return t


CASES = [
    ("test_traces_exist", lambda: setattr(H, "TRACES", []),
     "no traces at all"),
    ("test_every_trace_carries_its_conditions",
     lambda: setattr(H, "TRACES", GOOD + [no_run_date()]),
     "one trace with an empty run_date"),
    ("test_condition_keys_are_consistent_within_a_week",
     lambda: setattr(H, "TRACES", GOOD + [second_spelling()]),
     "week 2 spelling prompt_version a second way"),
    ("test_failures_flag_themselves",
     lambda: setattr(H, "TRACES", GOOD + [app_failure(i) for i in range(3)]),
     "three instrumented app failures with every step ok"),
    ("test_goldset_cases_are_unique",
     lambda: setattr(H, "load_goldset",
                     lambda: [{"case_id": "X", "week_added": 2}] * 2),
     "the same case id twice"),
    ("test_goldset_grew_with_the_project",
     lambda: setattr(H, "load_goldset",
                     lambda: [{"case_id": "A", "week_added": 2}]),
     "a gold set with one week in it"),
    ("test_judge_agrees_with_human_labels",
     lambda: setattr(J, "THRESHOLD", 0.15), "threshold 0.15"),
    ("test_judge_makes_no_false_passes",
     lambda: setattr(J, "THRESHOLD", 0.15), "threshold 0.15"),
    ("test_threshold_is_not_on_a_cliff",
     lambda: setattr(J, "THRESHOLD", 0.45),
     "threshold 0.45, the lower edge of the perfect band"),
    ("test_judge_makes_no_false_passes",
     lambda: setattr(J, "THRESHOLD", 0.35),
     "threshold 0.35 (a gentle slope, not a cliff: this gate catches it)"),
]

saved = (H.TRACES, H.load_goldset, J.THRESHOLD)
broke = 0
for name, sabotage, how in CASES:
    H.TRACES, H.load_goldset, J.THRESHOLD = saved
    getattr(H, name)()                       # healthy first: must pass
    sabotage()
    try:
        getattr(H, name)()
        print(f"[DID NOT FAIL] {name} ({how})")
    except AssertionError as exc:
        broke += 1
        print(f"[failed as it should] {name}\n    sabotage: {how}\n    "
              f"message: {str(exc).splitlines()[0][:150]}")
H.TRACES, H.load_goldset, J.THRESHOLD = saved
print(f"\n{broke}/{len(CASES)} gates failed when broken on purpose")
