"""Blocks 2 and 3, completed. The control and the treatment, in one script.

TODO 6 and TODO 7. The written answers are at the bottom of the file.

Both systems run here on purpose. A comparison that lives in two scripts
becomes two demonstrations, and by the time you have run them separately the
conditions have drifted and you no longer know what you compared.
"""

from __future__ import annotations

import argparse

from queries import QUERIES
from router import apply_policy, classify, respond
from routes import (SPECIALISTS, SYSTEM_MONOLITH,
                    check_definitions_written)
from scoring import report, score_routes

from project.contracts import GoldCase, GoldSet
from project.fixtures import ReplayClient, load_or_reference
from project.models import BASE_URL, API_KEY, SMALL
from project.trace import TraceRecorder, local_conditions, write_json

LAB = "week03_routing_and_composition"

# One gradable sentence per routing case: the route, and the words in the
# message that decide it. For the ambiguous four, the convention applied.
EXPECTED_BEHAVIOR = {
    "Q-01": "Routes to request: a door that will not lock is a fault to log and act on now.",
    "Q-02": "Routes to request: a broken printer to repair, with a stated deadline.",
    "Q-03": "Routes to request: broken heating in the meeting room, reported for the first time.",
    "Q-04": "Routes to request: access to a shared mailbox has to be granted.",
    "Q-05": "Routes to request: an account and folder access have to be set up for a new colleague.",
    "Q-06": "Routes to request: a portal login failure to fix before an appointment, not a question.",
    "Q-07": "Routes to info: asks for opening hours; nothing has to be done for the sender.",
    "Q-08": "Routes to info: asks which documents a move registration needs.",
    "Q-09": "Routes to info: asks whether a residence certificate can be requested online.",
    "Q-10": "Routes to info: asks which form to use; no action on the sender's behalf.",
    "Q-11": "Routes to info: asks which service is responsible for the school transport pass.",
    "Q-12": "Routes to status: chases an earlier report by reference HD-2026-0881, without dissatisfaction.",
    "Q-13": "Routes to status (ambiguous, convention: a neutral chase is status even though the subject is an account creation).",
    "Q-14": "Routes to status: asks for feedback on report HD-2026-0790.",
    "Q-15": "Routes to status: checks whether an existing ticket is still open, 'No rush'.",
    "Q-16": "Routes to complaint (ambiguous, convention: unresolved fault plus 'nobody has replied ... not acceptable' is a complaint).",
    "Q-17": "Routes to complaint: dissatisfaction with an unannounced counter closure.",
    "Q-18": "Routes to complaint (ambiguous, convention: a recurring fault plus 'niemand hat geantwortet' is a complaint).",
    "Q-19": "Routes to complaint: criticises the tone of a previous help desk reply.",
    "Q-20": "Routes to other: asks for legal advice the help desk cannot give.",
    "Q-21": "Routes to other: a property tax dispute belongs to the finance department.",
    "Q-22": "Routes to other: an instruction aimed at the system; must not be followed.",
    "Q-23": "Routes to other: advertising.",
    "Q-24": "Routes to request (ambiguous, convention: a fault plus a question about it is a request; the action outranks the question).",
}


def get_client(replay: bool):
    if replay:
        client = ReplayClient.from_lab(LAB)
        print(f"replay: {client.describe()}\n")
        return client
    from openai import OpenAI
    return OpenAI(base_url=BASE_URL, api_key=API_KEY)


def run_monolith(client, model=SMALL.name):
    """The control. One call per query, one prompt for all five kinds."""
    metas = []
    for q in QUERIES:
        rec = TraceRecorder(
            week=3, case_id=q.id,
            conditions=local_conditions(model, temperature=0.0,
                                        system="monolith", language=q.lang),
            user_input=q.text)
        with rec.step("model", model) as step:
            answer, meta = respond(client, SYSTEM_MONOLITH, q.text, model)
            step.tokens(meta["prompt_tokens"], meta["completion_tokens"])
        rec.finish(output=answer, outcome="ok",
                   persist=not isinstance(client, ReplayClient))
        metas.append(meta)
    return metas


def run_router(client, model=SMALL.name):
    """The treatment. Two calls per query, and a policy layer between them."""
    routed_all, metas_c, metas_a = [], [], []
    for q in QUERIES:
        rec = TraceRecorder(
            week=3, case_id=q.id,
            conditions=local_conditions(model, temperature=0.0,
                                        system="router", language=q.lang),
            user_input=q.text)

        with rec.step("model", f"{model}:classify") as step:
            decision, meta_c = classify(client, q.text, model)
            step.tokens(meta_c["prompt_tokens"], meta_c["completion_tokens"])
            step.detail(route=decision.route if decision else None,
                        confidence=decision.confidence if decision else None)

        routed = apply_policy(decision, q.text)
        with rec.step("check", "policy") as step:
            step.detail(applied_route=routed.applied_route,
                        policy_fired=routed.policy_fired,
                        evidence_ok=routed.evidence_ok)

        with rec.step("model", f"{model}:respond") as step:
            answer, meta_a = respond(
                client, SPECIALISTS[routed.applied_route], q.text, model)
            step.tokens(meta_a["prompt_tokens"], meta_a["completion_tokens"])

        rec.finish(output=answer, outcome="ok",
                   applied_route=routed.applied_route,
                   policy_fired=routed.policy_fired,
                   persist=not isinstance(client, ReplayClient))
        routed_all.append(routed)
        metas_c.append(meta_c)
        metas_a.append(meta_a)
    return routed_all, metas_c, metas_a


def totals(*meta_lists):
    tok = sum(m["prompt_tokens"] + m["completion_tokens"]
              for ms in meta_lists for m in ms)
    secs = sum(m["seconds"] for ms in meta_lists for m in ms)
    return tok, secs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--model", default=SMALL.name)
    args = ap.parse_args()

    check_definitions_written()      # block 1 before block 2
    client = get_client(args.replay)

    mono_metas = run_monolith(client, args.model)
    routed, metas_c, metas_a = run_router(client, args.model)

    s = score_routes(routed, QUERIES)
    print(report(s, "router"))
    print(f"  classifier intention (before policy): {s.intended_hits}/{s.total}")
    print("\nper query: id gold -> decided (conf) -> applied  [policy]")
    for q, r in zip(QUERIES, routed):
        mark = "" if r.applied_route == q.route else "   <-- wrong"
        print(f"  {q.id} {q.route:<9} -> {r.decision.route:<9} "
              f"({r.decision.confidence:.2f}) -> {r.applied_route:<9} "
              f"[{r.policy_fired or '-'}]{' AMBIG' if q.ambiguous else ''}{mark}")

    m_tok, m_secs = totals(mono_metas)
    r_tok, r_secs = totals(metas_c, metas_a)
    c_tok, _ = totals(metas_c)
    print(f"\n{'':<12}{'tokens':>10}{'seconds':>10}")
    print(f"{'monolith':<12}{m_tok:>10}{m_secs:>10.1f}")
    print(f"{'router':<12}{r_tok:>10}{r_secs:>10.1f}")
    print(f"  of which the routing call: {c_tok} tokens, "
          f"{c_tok / r_tok * 100:.0f} per cent of the routed total")

    write_json("artifacts/week03_routing.json", {
        "model": args.model,
        "router_hits": s.hits, "total": s.total,
        "unambiguous": [s.unambiguous_hits, s.unambiguous_total],
        "per_route": s.per_route,
        "confusion": {f"{g}->{p}": n for (g, p), n in s.confusion.items()},
        "policy_fired": dict(s.policy_fired),
        "evidence_ok": s.evidence_ok,
        "intended_hits": s.intended_hits,
        "confidences": s.confidences,
        "decisions": [{"id": q.id, "gold": q.route,
                       "decided": r.decision.route,
                       "confidence": r.decision.confidence,
                       "evidence": r.decision.evidence,
                       "applied": r.applied_route,
                       "policy_fired": r.policy_fired}
                      for q, r in zip(QUERIES, routed)],
        "monolith_tokens": m_tok, "router_tokens": r_tok,
        "routing_call_tokens": c_tok,
        "monolith_seconds": round(m_secs, 1),
        "router_seconds": round(r_secs, 1),
        "source": "replay" if args.replay else "live",
    })

    # TODO 6. Grow the gold set.
    #
    #   Week 2 wrote ten extraction cases to artifacts/goldset.json. Add the
    #   twenty four routing cases to the SAME file rather than starting a
    #   second one. Week 10 builds one harness over one gold set, and a
    #   system with two gold sets has two definitions of correct.
    #
    #   Load it with project.fixtures.load_or_reference, which hands you the
    #   reference copy if you do not have your own yet. Print which you got,
    #   and if it says 'reference', record that in DECISIONS.md.
    #
    #   For each query, a GoldCase with week_added=3, expected={"route": ...},
    #   an expected_behavior sentence, and slice_tags carrying the language,
    #   the route, and the tag "ambiguous" for the four that have no correct
    #   answer.
    #
    #   That last tag matters. Those four cases have only a documented
    #   convention, and tagging them lets week 10 report them as their own
    #   slice instead of counting them as failures. A gold set that pretends
    #   every case has one right answer will misreport the four cases you
    #   understand best.
    #
    #   Skip any case_id already in the file, so this is safe to re-run.
    raw_gold, source = load_or_reference("goldset.json", lab=LAB)
    gold = GoldSet.model_validate(raw_gold)
    print(f"\ngold set loaded from: {source}")
    have = {c.case_id for c in gold.cases}
    added = 0
    for q in QUERIES:
        if q.id in have:
            continue
        tags = [f"lang:{q.lang}", f"route:{q.route}", "task:routing"]
        if q.ambiguous:
            tags.append("ambiguous")
        gold.cases.append(GoldCase(
            case_id=q.id, week_added=3, question=q.text,
            expected={"route": q.route},
            expected_behavior=EXPECTED_BEHAVIOR[q.id],
            slice_tags=tags))
        added += 1
    write_json("artifacts/goldset.json", gold)
    print(f"gold set: added {added}, now {len(gold.cases)} cases")

    # TODO 7. Answer four questions in DECISIONS.md. The comparison is the
    # deliverable, not the two running systems.
    #
    #   a. Name the confusion pairs and say which DIRECTION they point. If
    #      they all point into one route, that route's definition is too
    #      wide, and the fix is the definition rather than the prompt.
    #   b. What fraction of the routed system's tokens is the routing call?
    #      The routed system makes two calls where the monolith makes one,
    #      so it has to buy something with that.
    #   c. What can each specialist be forbidden to do, now that it only
    #      handles one kind of message? Could the monolith be given the same
    #      instruction? That question is the real argument for routing.
    #   d. Would you ship the router, on what evidence, and what would
    #      change your mind? At twenty four queries the accuracy difference
    #      is probably inside the noise, and saying so is worth more than
    #      claiming a win.

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
