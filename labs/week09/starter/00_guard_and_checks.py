"""Checkpoint 1, offline: guard against each bad shape on purpose, guard
over every recorded raw response, and the checks on hand-made cases.

    python 00_guard_and_checks.py
"""

import json
import sys

from checks import run_checks
from vision import find_fixture, guard

sys.stdout.reconfigure(encoding="utf-8")
F = ["net_amount", "vat_amount", "total_amount"]

print("guard, on purpose:")
cases = [
    ("a) done_reason=length", '{"net_amount": "1 280.80"', "", "length"),
    ("b) empty, answer in thinking (think=False)", "",
     '{"net_amount": "", "vat_amount": "", "total_amount": ""}', "stop"),
    ("c) not JSON (prose drift)",
     '{"net_amount": "1 280.80", "vat_amount": "217.74 and the total is',
     "", "stop"),
    ("c) JSON but a list", '["1 280.80", "217.74", "1 498.54"]', "", "stop"),
    ("d) a required key missing",
     '{"net_amount": "1 280.80", "vat_amount": "217.74"}', "", "stop"),
    ("e) every value blank",
     '{"net_amount": "", "vat_amount": " ", "total_amount": null}', "",
     "stop"),
    ("good", '{"net_amount": "1 280.80", "vat_amount": "217.74", '
             '"total_amount": "1 498.54"}', "", "stop"),
]
for label, content, thinking, done in cases:
    parsed, why = guard(content, thinking, done, F)
    print(f"  {label:<44} -> {'ACCEPT ' + str(parsed) if parsed else 'refuse: ' + why}")

print("\nguard over the recorded raw responses (75 calls):")
rows = [json.loads(l) for l in find_fixture().read_text().splitlines() if l.strip()]
agree = disagree = 0
for r in rows:
    fields = list(r["fields"]) or (F if r["group"] != "identity" else [])
    if not fields:
        continue
    parsed, why = guard(r["raw_content"], "", r["done_reason"], fields)
    same = (why is None) == (r["failure"] is None)
    agree += same
    disagree += not same
    if not same:
        print(f"  differs: {r['doc']} {r['group']} {r['variant']}: "
              f"recorded failure={r['failure']!r}, mine={why!r}")
print(f"  agrees with the recorded verdict on {agree}, differs on {disagree}")

print("\nchecks:")
inv002 = {"invoice_number": "INV-002-LU", "purchase_order": None,
          "currency": "EUR", "net_amount": "727.35", "vat_amount": "123.65",
          "total_amount": "851.00"}
print("  INV-002, no purchase order:", run_checks(inv002).fired or "clean")
consistent_wrong = {"invoice_number": "INV-004-LU",
                    "purchase_order": "PO-2026-0452", "currency": "EUR",
                    "net_amount": "1 180.80", "vat_amount": "200.74",
                    "total_amount": "1 381.54"}
print(f"  1180.80 + 200.74 = {1180.80 + 200.74:.2f}; 1180.80 x 0.17 = "
      f"{1180.80 * 0.17:.3f}")
print("  wrong but self-consistent amounts:",
      run_checks(consistent_wrong).fired or "clean (every check passes)")
broken = dict(consistent_wrong, total_amount="1 391.54")
print("  same with the total misread by 10:", run_checks(broken).fired)
print("  '12 34 56' as an amount:",
      run_checks(dict(inv002, total_amount="12 34 56")).fired)
