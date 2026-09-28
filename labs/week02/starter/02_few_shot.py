"""Block 3. The few-shot variant, and the honest comparison.

    python 02_few_shot.py --replay
    python 02_few_shot.py

Same schema, same scorer, same ten documents. One variable changes, which is
the presence of examples. That is the whole experimental design, and it is
the part most student comparisons get wrong.

Two ways to break it, both easy and both fatal:

  * editing the schema or the scorer between the two runs, which makes the
    two numbers incomparable
  * taking examples from DOCS, which turns the second measurement into a
    memory test. Examples come from EXAMPLE_POOL, which is held out for
    exactly this reason.

Two TODO markers.
"""

from __future__ import annotations

import argparse
import json

from documents import DOCS, EXAMPLE_POOL, GOLD, Doc, Gold
from extractor import SYSTEM_ZERO_SHOT, get_client, run_variant
from scoring import compare

from project.prices import PRICE_DATE, estimate
from project.trace import write_json


# --------------------------------------------------------------------------
# TODO 5. Choose your examples and build the block.
# --------------------------------------------------------------------------

def few_shot_block(n: int = 4) -> str:
    """Return the example block that gets appended to the system prompt.

    Choose from EXAMPLE_POOL, never from DOCS. Three to five examples. Fewer
    is usually better than more, and you pay for every one of them in input
    tokens on every single call, forever.

    Choose deliberately, one per thing you could not say clearly in words:

      * a boundary you struggled to define, for example the line between
        facilities and hardware
      * a message with no stated deadline, which demonstrates the null
        convention rather than describing it
      * a message in a language other than English, because the corpus is
        multilingual and an all English example block quietly teaches the
        model that English is the norm

    Write the reason for each choice in DECISIONS.md. "It seemed useful" is
    not a reason, and at the checkpoint you will be asked which field each
    example was meant to move.

    One trap worth knowing before you fall into it. Whatever you show in the
    `quote` field of your examples is what the model will imitate. If your
    examples carry truncated or tidied quotes, you have just taught it to
    stop copying verbatim, and the field that scored perfectly zero-shot
    will get worse. Look at the recording if you want to see that happen.
    """
    return render_block(chosen_examples()[:n])


# Each entry: pool id, the verbatim quote shown, and the job it does.
# The quotes are copied out of the pool text and asserted below, so the block
# can never show the model a tidied quote.
CHOICES = [
    ("EX-03", "Ersatz waere bis zum 20/09/2026 gut.",
     "German; DD/MM/YYYY becomes ISO; a broken device is hardware"),
    ("EX-02", "avec une personne a l'interieur. Intervention immediate "
              "necessaire.",
     "French; facilities, not access, for the building; urgent; null date"),
    ("EX-01", "I can still get in through the main door, so it is not "
              "blocking me.",
     "access/hardware boundary (badge is access); standard; null date"),
    ("EX-04", "For information only: the new intranet search will be "
              "switched on next week.",
     "info; 'next week' is relative, so due_date stays null"),
]


def chosen_examples(choices=CHOICES) -> list[tuple[Doc, Gold, str]]:
    pool = {doc.id: (doc, gold) for doc, gold in EXAMPLE_POOL}
    eval_ids = {d.id for d in DOCS}
    out = []
    for ex_id, quote, _why in choices:
        assert ex_id not in eval_ids, f"{ex_id} is in the evaluation set"
        doc, gold = pool[ex_id]
        assert quote in doc.text, f"{ex_id}: example quote is not verbatim"
        out.append((doc, gold, quote))
    return out


def render_block(examples, labelled: bool = True) -> str:
    """Examples as message/record pairs, the record exactly as the schema
    wants it. `labelled=False` drops the Message:/Record: delimiters, for
    the no_delimiter sensitivity variant."""
    parts = ["Examples (each record is exactly what you should return for "
             "that message):", ""]
    for doc, gold, quote in examples:
        record = json.dumps({"category": gold.category,
                             "urgency": gold.urgency,
                             "due_date": gold.due_date,
                             "quote": quote}, ensure_ascii=False)
        if labelled:
            parts += [f"Message: {doc.text}", f"Record: {record}", ""]
        else:
            parts += [doc.text, record]
    return "\n".join(parts)


SYSTEM_FEW_SHOT = SYSTEM_ZERO_SHOT + "\n" + few_shot_block()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", action="store_true")
    args = ap.parse_args()

    client = get_client(args.replay)

    zero_board, _, zero_metas = run_variant(client, SYSTEM_ZERO_SHOT,
                                            "zero-shot", DOCS, GOLD)
    few_board, _, few_metas = run_variant(
        client, SYSTEM_FEW_SHOT, "few-shot",
        DOCS, GOLD)

    print(compare(zero_board, few_board, "zero-shot", "few-shot"))

    zero_tok = sum(m["prompt_tokens"] for m in zero_metas)
    few_tok = sum(m["prompt_tokens"] for m in few_metas)
    per_call = (few_tok - zero_tok) / len(DOCS)
    print(f"\nexample block costs {per_call:.0f} input tokens per call, "
          f"{per_call * 1000:.0f} per thousand calls")

    est = estimate(round(per_call), 0, tier="small")
    print(f"example block alone: {est.per_thousand:.4f} EUR per thousand "
          f"calls on the small tier, price list {PRICE_DATE}. Estimate.")

    print("\nfailures, zero-shot:")
    for f in zero_board.failures:
        print("  ", *f)
    print("failures, few-shot:")
    for f in few_board.failures:
        print("  ", *f)

    write_json(f"artifacts/week02_comparison{'_replay' if args.replay else ''}.json", {
        "source": "replay (reference answers)" if args.replay else "live",
        "examples": [c[0] for c in CHOICES],
        "zero_shot": {"hits": zero_board.hits, "invalid": zero_board.invalid,
                      "failures": zero_board.failures},
        "few_shot": {"hits": few_board.hits, "invalid": few_board.invalid,
                     "failures": few_board.failures},
        "extra_input_tokens_per_call": round(per_call, 1),
        "example_block_eur_per_thousand_small_estimate":
            round(est.per_thousand, 4),
        "price_list_date": PRICE_DATE,
    })

    # TODO 6. Read the comparison table and answer four questions in
    # DECISIONS.md. The table is the deliverable, not the two runs.
    #
    #   a. Which fields moved, and which did not move at all? Do not report
    #      one overall number. The interesting content is that they do not
    #      move together.
    #
    #   b. Did any field get WORSE? If one did, say which and diagnose it.
    #      This is the most valuable observation available today and it is
    #      the one students skip past looking for a win.
    #
    #   c. Did an error disappear, or did it change shape? A wrong label that
    #      became a different wrong label is not a fix. Look at the failure
    #      lines, not just the counts.
    #
    #   d. Would you ship the few-shot variant? Give the evidence, the token
    #      cost per thousand calls, and one sentence saying what would change
    #      your mind. "It scored higher" is not sufficient on ten records,
    #      and saying so is worth more marks than claiming a win.

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
