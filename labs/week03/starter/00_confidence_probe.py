"""Before choosing CONFIDENCE_FLOOR (TODO 3a): look at the distribution.

    python 00_confidence_probe.py            # live
    python 00_confidence_probe.py --replay

Runs only the classifying call over the 24 queries and prints route,
confidence and whether the evidence is verbatim. No policy is applied.
"""

from __future__ import annotations

import argparse
import collections
import importlib.util
import sys
from pathlib import Path

from queries import QUERIES
from router import classify

from project.trace import write_json

_spec = importlib.util.spec_from_file_location(
    "compare_mod", Path(__file__).with_name("01_compare.py"))
_cmp = importlib.util.module_from_spec(_spec)
sys.modules["compare_mod"] = _cmp
_spec.loader.exec_module(_cmp)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", action="store_true")
    args = ap.parse_args()
    client = _cmp.get_client(args.replay)

    rows = []
    for q in QUERIES:
        d, meta = classify(client, q.text)
        ok = bool(d and d.evidence) and d.evidence in q.text
        rows.append({"id": q.id, "gold": q.route,
                     "route": d.route if d else None,
                     "confidence": d.confidence if d else None,
                     "evidence_ok": ok, "evidence": d.evidence if d else None,
                     "seconds": round(meta["seconds"], 2)})
        r = rows[-1]
        print(f"{q.id}  gold {q.route:<9} got {str(r['route']):<9} "
              f"conf {r['confidence']}  evidence_ok {ok}", flush=True)

    confs = [r["confidence"] for r in rows if r["confidence"] is not None]
    print(f"\nconfidence: min {min(confs)} max {max(confs)} "
          f"distinct {len(set(confs))}")
    print("histogram:", dict(sorted(collections.Counter(confs).items())))
    wrong = [r["confidence"] for r in rows if r["route"] != r["gold"]]
    right = [r["confidence"] for r in rows if r["route"] == r["gold"]]
    print(f"confidence when right: {sorted(right)}")
    print(f"confidence when wrong: {sorted(wrong)}")
    write_json(f"artifacts/week03_confidence_probe"
               f"{'_replay' if args.replay else ''}.json",
               {"source": "replay" if args.replay else "live", "rows": rows})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
