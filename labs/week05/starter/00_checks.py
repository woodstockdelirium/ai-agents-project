"""Checkpoint 1, offline: the validator on a broken plan, and apply_fix
refusing. No model is called.

    python 00_checks.py
"""

from agents import Plan, validate_plan
from repo import Work, apply_fix, run_tests

work = Work.fresh()
try:
    r = run_tests(work)
    print(f"fresh copy: run={r.ran} failures={r.failures} errors={r.errors}")
    print([ln for ln in r.output.splitlines() if ln.startswith("FAIL")])

    broken = Plan(goal="make the test pass",
                  steps=["Edit the test file test_pricing.py to expect 84.24"],
                  suspect_file=" toyrepo/billing.py")
    ok, problems = validate_plan(broken)
    print(f"\nbroken plan -> ok={ok}")
    for p in problems:
        print("  ", p)

    print("\napply_fix refusals:")
    for label, args in [
        ("a test file", ("tests/test_pricing.py", "65.52", "84.24")),
        ("a line that is not there",
         ("discounts.py", "return start_hour >= 21", "return True")),
        ("an ambiguous line", ("discounts.py", "return", "pass")),
        ("a file that does not exist", ("billing.py", "x", "y")),
    ]:
        print(f"  {label:<28} {apply_fix(work, *args)}")
    print(f"\nsuite after the refusals: green={run_tests(work).passed} "
          f"(unchanged)")
finally:
    work.cleanup()
