"""Block 4. What one call costs, in the three currencies that matter here.

    python 03_cost.py

You are running locally, so nothing you do today costs money. That is
convenient and it is also a distortion, because in any job you take,
somebody watches the bill. So this block measures the two costs that are
real on your machine, and estimates the one that is not.

  seconds   measured, and it is dominated by how much the model writes
  memory    measured, and it decides which model you can run at all
  euros     estimated from a dated price list, and labeled as an estimate

Two TODO markers.
"""

from __future__ import annotations

import subprocess
import time

from openai import OpenAI

from project.models import BASE_URL, API_KEY, LARGE, SMALL, loaded_models
from project.prices import PRICE_DATE, estimate, local_cost_note
from project.trace import write_json

SHORT = "What is the capital of Luxembourg? Answer in one word."
LONG = ("A resident asks whether they need a parking vignette if they park "
        "in a visitor bay. Explain what information you would need before "
        "answering, and why.")


def timed(client, prompt: str, model: str, max_tokens: int = 200):
    t0 = time.perf_counter()
    reply = client.chat.completions.create(
        model=model, temperature=0.0, max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}])
    return reply, time.perf_counter() - t0


def main() -> int:
    client = OpenAI(base_url=BASE_URL, api_key=API_KEY)
    rows = []

    # Cost one, seconds. Two prompts, same model, same settings, and the
    # only thing that changes is how much the model has to write.
    for label, prompt in (("short", SHORT), ("long", LONG)):
        reply, secs = timed(client, prompt, SMALL.name)
        rows.append({
            "case": label, "model": SMALL.name, "seconds": round(secs, 3),
            "prompt_tokens": reply.usage.prompt_tokens,
            "completion_tokens": reply.usage.completion_tokens,
        })
        print(f"{label:<6} {secs:>6.2f}s  "
              f"in {reply.usage.prompt_tokens:>4} "
              f"out {reply.usage.completion_tokens:>4}")

    ratio = rows[1]["seconds"] / max(rows[0]["seconds"], 1e-9)
    print(f"\nThe long answer took {ratio:.0f} times as long as the short "
          f"one.\nCompare that with the ratio of their output tokens.\n")

    # TODO 7. Measure the cold start, which is the number the recording
    # deliberately leaves out and the largest one you will see today.
    #
    #   1. Free the model from memory:
    #        subprocess.run(["ollama", "stop", SMALL.name])
    #   2. Time one call, exactly as `timed` does above.
    #   3. Time a second, identical call.
    #
    #   Record both. The first includes loading several gigabytes from disk,
    #   the second does not.
    #
    #   Then answer, in DECISIONS.md: your system will call two different
    #   models. What does this measurement tell you about switching between
    #   them inside one request, and what would you do instead?
    subprocess.run(["ollama", "stop", SMALL.name], check=False)
    time.sleep(2)                       # let the server actually unload it
    cold_reply, cold_s = timed(client, SHORT, SMALL.name)
    warm_reply, warm_s = timed(client, SHORT, SMALL.name)
    cold = {"cold_s": round(cold_s, 3), "warm_s": round(warm_s, 3),
            "ratio": round(cold_s / max(warm_s, 1e-9), 1)}
    print(f"cold start {cold_s:>6.2f}s  warm {warm_s:>6.2f}s  "
          f"ratio {cold['ratio']:.0f}x")
    resident = [m for m in loaded_models() if m.get("name") == SMALL.name]
    if resident:
        m = resident[0]
        cold["resident_gb"] = round(m.get("size", 0) / 1e9, 2)
        cold["resident_vram_gb"] = round(m.get("size_vram", 0) / 1e9, 2)
        cold["context_length"] = m.get("context_length")
        print(f"resident   {cold['resident_gb']:.2f} GB "
              f"({cold['resident_vram_gb']:.2f} GB on the GPU), "
              f"context {cold['context_length']}")

    # TODO 8. Estimate what a real evaluation run would cost hosted.
    #
    #   In week 10 you build a golden set and run it. Assume 200 cases, each
    #   costing what your `long` case above cost in tokens, run once a night
    #   for the fourteen weeks of this course.
    #
    #   Use project.prices.estimate(input_tokens, output_tokens, tier=...)
    #   and compute it on the "small" tier and on the "large" tier.
    #
    #   Print both, then write the two numbers in DECISIONS.md next to one
    #   sentence: which tier would you run nightly, which would you run
    #   before a release, and why not the same one for both.
    #
    #   Label them as estimates. They are not measurements and the price
    #   list is dated {PRICE_DATE}.
    CASES, NIGHTS = 200, 14 * 7
    long_row = rows[1]
    nightly = {}
    print(f"\nGolden set: {CASES} cases x {NIGHTS} nights, each case at the "
          f"token cost of `long` ({long_row['prompt_tokens']} in, "
          f"{long_row['completion_tokens']} out). ESTIMATE, price list "
          f"{PRICE_DATE}.")
    for tier in ("small", "large"):
        est = estimate(long_row["prompt_tokens"] * CASES,
                       long_row["completion_tokens"] * CASES, tier=tier)
        nightly[tier] = {"one_run_eur": round(est.total, 4),
                         "semester_eur": round(est.total * NIGHTS, 2)}
        print(f"  {tier:<6} one run {est.total:>8.4f} EUR   "
              f"semester {est.total * NIGHTS:>8.2f} EUR   (estimate)")

    write_json("artifacts/week01_cost.json",
               {"rows": rows, "cold_start": cold,
                "golden_set_estimate": {"cases": CASES, "nights": NIGHTS,
                                        "tiers": nightly,
                                        "label": "estimate"},
                "price_list_date": PRICE_DATE})
    print(local_cost_note())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
