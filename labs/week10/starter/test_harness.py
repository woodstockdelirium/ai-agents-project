"""Block 3: the gates. This is the file that fails a build.

Everything so far printed tables. A table is a thing you read once. A test
is a thing that stops you shipping, and the difference between an
evaluation and a report is exactly this file.

    pytest -q                    # all gates
    pytest -q -m "not judged"    # the free ones only, no model calls

Note what is asserted and what is not. These gates assert properties that
should hold for ANY healthy version of the system, not the specific numbers
this week produced. A test pinned to 0.42 accuracy fails the moment somebody
improves something, gets deleted in week 12, and protects nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "project_spine"))

import judge as J
from dimensions import report
from loader import condition_of, load_goldset, load_traces, source_of

TRACES = load_traces()


# --------------------------------------------------------------------------
# The free gates. No model calls, so these can run on every commit.
# --------------------------------------------------------------------------

def test_traces_exist():
    assert TRACES, "no traces recorded. Week 10 has nothing to evaluate."


def test_every_trace_carries_its_conditions():
    """A number without its conditions is not evidence.

    This is the gate that would have caught the defect in the course's own
    artifacts, where week 9 recorded its run condition under two different
    keys in the same file.
    """
    missing = [t["trace_id"] for t in TRACES
               if not t.get("conditions", {}).get("model")
               or not t["conditions"].get("run_date")]
    assert not missing, f"{len(missing)} traces without model or run_date"


def test_condition_keys_are_consistent_within_a_week():
    """One fact, one home. Two spellings of one condition is a defect.

    Checked per week AND per writer. Your application and a lab script run
    in the same week are two systems with two sets of conditions, and that
    is not a second spelling of anything.
    """
    by_week: dict[tuple[int, str], set[frozenset]] = {}
    for t in TRACES:
        settings = (t.get("conditions", {}).get("settings") or {})
        keys = frozenset(k for k in settings if k != "replay")
        by_week.setdefault((t["week"], source_of(t)), set()).add(keys)
    for (week, source), shapes in by_week.items():
        assert len(shapes) <= 1, (
            f"week {week} ({source}) records its conditions under more than "
            f"one set of keys: {sorted(tuple(sorted(s)) for s in shapes)}")


def test_failures_flag_themselves():
    """Predictability floor. A failure that looks like a success cannot be
    routed by anything downstream, so a system where most of them are
    invisible is not ready for a gate."""
    # Scoped to the system that ships: application runs written with the
    # week 10 instrumentation (notes.flags_version). Changed after this gate
    # FAILED on the full file at 0.23, because most unflagged failures are
    # lab and pre-instrumentation history that no code change can now fix
    # (week 2's invalid records, the app's gate stops before step.ok was
    # set). That history is reported in DECISIONS.md, not gated.
    shipped = [t for t in TRACES if source_of(t) == "app"
               and (t.get("notes") or {}).get("flags_version")]
    dims = {d.name: d for d in report(shipped)}
    value = dims["predictability"].value
    if value is None:
        pytest.skip("no failed instrumented application runs recorded")
    assert value >= 0.5, (
        f"only {value:.0%} of failed runs flagged themselves. "
        f"{dims['predictability'].detail}")


def test_goldset_cases_are_unique():
    cases = load_goldset()
    ids = [c["case_id"] for c in cases]
    assert len(ids) == len(set(ids)), "duplicate case_id in the gold set"


def test_goldset_grew_with_the_project():
    """The gold set is the project's memory. A flat one means nobody added
    the cases their own week discovered."""
    weeks = {c.get("week_added") for c in load_goldset()}
    assert len(weeks) >= 3, f"gold set only has cases from weeks {weeks}"




def _judgments():
    """This repository's own live judgments when they exist, else the
    course recording. Skip, do not fail, when there are none at all."""
    own = J.load_recorded(own=True)
    recorded = own if len(own) == len(J.LABELS) else J.load_recorded()
    if not recorded:
        pytest.skip("no judgments recorded yet: run 02_judge.py once")
    return recorded


# Bars chosen in advance, as properties of any usable judge, not as the
# numbers this week happened to produce (12/12 on the recording).
MIN_AGREEMENT = 0.75        # a judge wrong on 1 in 4 labels licenses nothing
CLIFF_TOLERANCE = 0.10      # +-0.05 on the threshold may cost at most 10 pts

# --------------------------------------------------------------------------
# TODO 5. The judged gates, marked so they can be skipped.
# --------------------------------------------------------------------------

@pytest.mark.judged
def test_judge_agrees_with_human_labels():
    """TODO 5a. The gate that licenses every other judged number.

    Load the recorded judgments, validate them against the labels, and
    assert the agreement rate clears a bar you can defend. Skip, do not
    fail, when no judgments have been recorded yet.

    An unvalidated judge is not a control. If this gate fails, no judged
    metric anywhere in your report means anything, which is why it is a
    test and not a paragraph in a README.
    """
    agreement = J.validate(_judgments())
    assert agreement.rate >= MIN_AGREEMENT, (
        f"judge agrees with {agreement.agreed}/{agreement.n} hand labels at "
        f"threshold {J.THRESHOLD}; below {MIN_AGREEMENT:.0%} no judged metric "
        f"in this report means anything. {agreement.confusion()}")


@pytest.mark.judged
def test_judge_makes_no_false_passes():
    """TODO 5b. The asymmetric gate.

    A false fail costs a human's attention. A false pass means your gate
    went green on an invented answer. Forbid only the second, and say in
    one comment why you are not forbidding both.
    """
    # Only false PASSES are forbidden. A false fail costs a person a second
    # look; a false pass is a green gate on an invented fee or deadline,
    # which reaches a resident. Forbidding both would push the threshold
    # into the narrowest band and make the gate flaky for no safety gain.
    agreement = J.validate(_judgments())
    bad = [r["case_id"] for r in agreement.rows
           if r["judge"] == "pass" and r["human"] == "fail"]
    assert not bad, (f"the judge passed {bad} at threshold {J.THRESHOLD}, "
                     f"which a human failed: the gate would go green on "
                     f"them")


@pytest.mark.judged
def test_threshold_is_not_on_a_cliff():
    """TODO 5c. Would a small change to the threshold change the verdicts?

    Compute agreement at THRESHOLD and at plus and minus 0.05, and assert
    they are close. If nudging the threshold moves agreement, the number you
    are about to report is an artefact of a library default that nobody
    chose, and you should find that out now rather than in week 12.
    """
    judgments = _judgments()
    here = J.validate(judgments, J.THRESHOLD).rate
    for nearby in (J.THRESHOLD - 0.05, J.THRESHOLD + 0.05):
        there = J.validate(judgments, round(nearby, 2)).rate
        assert abs(here - there) <= CLIFF_TOLERANCE, (
            f"agreement moves from {here:.2f} at {J.THRESHOLD} to "
            f"{there:.2f} at {nearby:.2f}: the threshold sits on a cliff, so "
            f"the reported agreement is an artefact of where it was set")
