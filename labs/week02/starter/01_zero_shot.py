"""Block 2. The zero-shot baseline, scored per field.

    python 01_zero_shot.py --replay     # the shipped recording, instant
    python 01_zero_shot.py              # your own model, about 45 seconds

Develop your scorer against `--replay`. The recording holds every model
answer for both variants, so your scorer runs in well under a second and you
can iterate on it properly instead of waiting forty-five seconds to find out
you compared the wrong field.

The recording contains real failures, because the model really does make
them. If your scorer reports forty out of forty, your scorer does nothing.

One TODO marker here. TODO 1 to 4 live in extractor.py and scoring.py, and
this file will not run until they are done.
"""

from __future__ import annotations

import argparse

from documents import DOCS, GOLD
from extractor import (PROMPT_VERSION, SYSTEM_ZERO_SHOT, get_client,
                       run_variant)

from project.contracts import GoldCase, GoldSet
from project.prices import estimate
from project.trace import write_json

# One sentence per case that a colleague could grade against, naming the
# evidence in the message that decides each field.
EXPECTED_BEHAVIOR = {
    "REQ-01": "Extracts access / urgent with no due date: the user is locked "
              "out of the portal before an appointment 'tomorrow', which is "
              "relative and must stay null.",
    "REQ-02": "Extracts hardware / standard with due date 2026-09-15, reading "
              "'15/09/2026' as European day/month; a broken printer is "
              "hardware even though it sits in a building.",
    "REQ-03": "Extracts billing / standard with no due date: a disputed "
              "canteen invoice where the sender says 'Es eilt nicht'.",
    "REQ-04": "Extracts facilities / urgent with no due date: an unlocked "
              "entrance door is a building security risk now, not an access "
              "(account) problem.",
    "REQ-05": "Extracts access / standard with no due date: a new account and "
              "folder permissions, explicitly 'pas urgent'; 'avant la fin du "
              "mois' and 'lundi' are relative and must stay null.",
    "REQ-06": "Extracts billing / info with no due date: a supplier reference "
              "change where 'No action needed' means nothing is requested.",
    "REQ-07": "Extracts facilities / standard with due date 2026-10-01 from "
              "'1. Oktober 2026'; broken heating is the building, and a "
              "deadline weeks away is not urgent.",
    "REQ-08": "Extracts hardware / urgent with no due date: the file server "
              "is down and the whole team is blocked 'aujourd'hui', which is "
              "relative.",
    "REQ-09": "Extracts other / info with no due date: a suggestion to "
              "publish opening hours, 'Not a problem, just a suggestion'.",
    "REQ-10": "Extracts access / standard with no due date: shared mailbox "
              "access, where 'before the end of the month' is relative and "
              "must stay null.",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", action="store_true")
    args = ap.parse_args()

    client = get_client(args.replay)
    board, records, metas = run_variant(client, SYSTEM_ZERO_SHOT,
                                        "zero-shot", DOCS, GOLD)

    if board.failures:
        print("failures worth reading:")
        for doc_id, fieldname, note in board.failures[:10]:
            print(f"  {doc_id}  {fieldname:<9} {note}")

    n = len(metas)
    p_tok = sum(m["prompt_tokens"] for m in metas) / n
    c_tok = sum(m["completion_tokens"] for m in metas) / n
    est = estimate(round(p_tok), round(c_tok), tier="small")
    print(f"\nper call: {p_tok:.0f} input, {c_tok:.0f} output tokens. "
          f"{est.summary()}")

    write_json(f"artifacts/week02_zero_shot{'_replay' if args.replay else ''}.json", {
        "variant": "zero-shot",
        "source": "replay (reference prompt answers)" if args.replay else "live",
        "prompt_version": PROMPT_VERSION,
        "hits": board.hits, "total": board.total, "invalid": board.invalid,
        "failures": board.failures,
        "mean_prompt_tokens": round(p_tok, 1),
        "mean_completion_tokens": round(c_tok, 1),
        "seconds": [round(m["seconds"], 2) for m in metas],
        "eur_per_thousand_small_estimate": round(est.per_thousand, 4),
    })

    # TODO 7. Write the gold set into the project spine.
    #
    #   Build a GoldSet out of the ten documents and their annotations and
    #   write it to artifacts/goldset.json with
    #   project.trace.write_json(...).
    #
    #   For each document, one GoldCase with:
    #     case_id           the document id
    #     week_added        2
    #     question          the document text
    #     expected          the gold annotation, as a dict
    #     expected_behavior one sentence a colleague could grade against.
    #                       "extracts category access and urgency standard,
    #                       with no due date because the message only says
    #                       'before the end of the month'" is a good one.
    #                       "works" is not.
    #     slice_tags        at least the language, so week 10 can report per
    #                       language instead of as one average
    #
    #   This is not busywork and it is not for today. Week 3 adds route
    #   labels to this file, week 7 adds retrieval questions, and week 10
    #   builds the evaluation harness on whatever is in it by then. Ten
    #   careful cases now is the cheapest week 10 you will ever have.
    #
    #   Then run: python -m project.verify
    week2_cases = [
        GoldCase(
            case_id=doc.id,
            week_added=2,
            question=doc.text,
            expected={"category": GOLD[doc.id].category,
                      "urgency": GOLD[doc.id].urgency,
                      "due_date": GOLD[doc.id].due_date},
            expected_behavior=EXPECTED_BEHAVIOR[doc.id],
            slice_tags=[f"lang:{doc.lang}", "task:extraction",
                        "due_date:present" if GOLD[doc.id].due_date
                        else "due_date:null"],
        )
        for doc in DOCS
    ]
    # Merge, never replace. Later weeks append their own cases to this same
    # file, and rerunning week 2 used to overwrite the whole gold set with
    # these ten (found by re-running every lab on 2026-12-10). Existing
    # cases are kept; only missing week 2 ids are added.
    from project.fixtures import load_or_reference
    try:
        existing, _ = load_or_reference("goldset.json",
                                        lab="week02_prompting_and_extraction")
        goldset = GoldSet.model_validate(existing)
    except FileNotFoundError:
        goldset = GoldSet()
    have = {c.case_id for c in goldset.cases}
    goldset.cases.extend(c for c in week2_cases if c.case_id not in have)
    path = write_json("artifacts/goldset.json", goldset)
    print(f"wrote {path} ({len(goldset.cases)} cases)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
