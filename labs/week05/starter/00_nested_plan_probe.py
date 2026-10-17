"""TODO 1, measured: does the nested Step schema work on this model?

    python 00_nested_plan_probe.py

The starter says a list of nested Step objects fails on qwen2.5:7b with
"Exceeded maximum output retries". This runs the same planner prompt with
the nested schema and with the flat one, once each, on the model this
machine can run.
"""

import asyncio
import sys
import time
from typing import Literal

from pydantic import BaseModel
from pydantic_ai import Agent

from agents import MODEL, MODEL_NAME, Plan, planner, validate_plan

TASK = ("A test is failing. The off-peak discount is meant to apply to "
        "bookings that start at 20:00 or later, but a booking starting "
        "exactly at 20:00 does not receive it. Fix the bug. Do not change "
        "any test file.")


class Step(BaseModel):
    tool: Literal["run_tests", "read_file", "replace_line"]
    argument: str
    why: str


class NestedPlan(BaseModel):
    goal: str
    steps: list[Step]
    suspect_file: str


nested = Agent(MODEL, output_type=NestedPlan, retries=3,
               system_prompt=planner._system_prompts[0]
               if hasattr(planner, "_system_prompts") else "Plan the fix.")


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"model {MODEL_NAME}\n")
    for label, agent in (("nested list[Step]", nested),
                         ("flat list[str]", planner)):
        t0 = time.perf_counter()
        try:
            r = await agent.run(TASK)
            print(f"{label}: OK in {time.perf_counter() - t0:.0f}s, "
                  f"{r.usage.total_tokens} tokens, "
                  f"{r.usage.requests} request(s)")
            print(f"  {r.output.model_dump_json()}")
            if isinstance(r.output, Plan):
                print(f"  validate_plan: {validate_plan(r.output)}")
        except Exception as exc:                          # noqa: BLE001
            print(f"{label}: FAILED in {time.perf_counter() - t0:.0f}s: "
                  f"{type(exc).__name__}: {exc}")


asyncio.run(main())
