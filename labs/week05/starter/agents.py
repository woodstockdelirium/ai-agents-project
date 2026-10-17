"""The three agents, on Pydantic AI. TODO 1 to 5.

This is the week the hand-rolled loop of weeks 1 to 4 gives way to a
framework. Read the week 4 `agent.py` next to this file: the loop, the
message list, the tool dispatch, and the schema envelope are all gone. What
is left is the part that was always the design.

Nothing underneath has changed. Pydantic AI is making the same calls to the
same endpoint in the same wire format. That is why you wrote the loop first.
"""

from __future__ import annotations

import re
import time
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext

from repo import Work, apply_fix, diff_summary, run_tests

from project.models import LARGE, SMALL, pydantic_ai_model

# qwen2.5:7b (LARGE) is not installed on this machine and does not fit beside
# the 4B in 8 GB, so every agent here runs on SMALL. See DECISIONS.md.
MODEL_NAME = SMALL.name
MODEL = pydantic_ai_model(SMALL)


# --------------------------------------------------------------------------
# TODO 1. The plan schema, and a warning about its shape.
# --------------------------------------------------------------------------
#
# The obvious schema for a plan is a list of structured steps:
#
#     class Step(BaseModel):
#         tool: Literal[...]
#         argument: str
#         why: str
#
# It fails on this model, every time, with "Exceeded maximum output
# retries". A flat list of strings works. That is measured, not folklore.


class Plan(BaseModel):
    """TODO 1. Three fields: a goal, the steps, and the file you suspect.

    Read the comment above before you choose the type of `steps`. The
    obvious answer, a list of nested Step objects, does not work on this
    model. Keep it flat.
    """

    goal: str
    # TODO 1a. A flat list of strings, one instruction each, in order. No
    # nested objects, no min/max in the schema: the count is checked by
    # validate_plan, where a violation is a readable problem rather than an
    # output retry.
    steps: list[str] = Field(
        description="Two to six short steps, in order, one sentence each.")
    # TODO 1b.
    suspect_file: str = Field(
        description="The single file most likely to contain the bug, as a "
                    "bare file name such as 'pricing.py'.")


planner = Agent(MODEL, output_type=Plan, retries=3,
                system_prompt=(
    "You plan a small change to a Python repository. You have NO tools and "
    "you must not attempt to act: you are producing a plan that a person "
    "will read before anything runs.\n"
    "Keep it to between two and six steps. Name the file you suspect."))


# --------------------------------------------------------------------------
# TODO 2. Validating the plan, for free, before anything runs.
# --------------------------------------------------------------------------

KNOWN_FILES = {"booking.py", "discounts.py", "pricing.py", "report.py"}


def validate_plan(plan: Plan) -> tuple[bool, list[str]]:
    """TODO 2. Four free checks. No model, no cost, run before anything else.

    Return (ok, problems). Check that:

      * the step count is inside a range you choose and can defend
      * `suspect_file` names a file that actually exists in the repository
      * some step runs the tests, because a plan with no verification step
        has no way of knowing whether it worked
      * no step proposes editing a test, which `apply_fix` refuses anyway

    A plan is an artifact you inspect. Inspecting it takes fifteen seconds
    and catches most of the failures you would otherwise spend the session
    debugging.

    Decide what happens on a failed check, repair once or refuse, and write
    the decision in DECISIONS.md.
    """
    problems: list[str] = []
    if not 2 <= len(plan.steps) <= 6:
        problems.append(f"{len(plan.steps)} steps; a one-line fix needs "
                        f"between 2 and 6")
    # Whitespace and a leading directory are normalised, nothing else: the
    # file still has to be one that exists.
    name = plan.suspect_file.strip().replace("\\", "/").split("/")[-1]
    if name not in KNOWN_FILES:
        problems.append(f"suspect_file {plan.suspect_file!r} is not one of "
                        f"{sorted(KNOWN_FILES)}")
    # A verification step mentions the tests together with running,
    # verifying, passing or checking them, in either order.
    if not any((re.search(r"\btest", step, re.I)
                and re.search(r"\b(run|re-?run|execute|verify|pass|green|"
                              r"check|confirm)", step, re.I))
               or re.search(r"run_tests|pytest", step, re.I)
               for step in plan.steps):
        problems.append("no step runs the tests, so nothing would verify it")
    for step in plan.steps:
        # "Do not change the tests" is the opposite of proposing it.
        if re.search(r"\b(do not|don't|never|without|no)\b", step, re.I):
            continue
        # The verb has to act ON a test file. "Save the change and run the
        # test suite" mentions both a change and the tests, and is the
        # false positive that refused a correct plan in the live run
        # (B run 2), so a step that runs or verifies the tests is exempt.
        if re.search(r"\b(run|re-?run|execute|verify|confirm)\b[^.]*\btest",
                     step, re.I):
            continue
        if re.search(r"\b(edit|modify|change|update|rewrite|delete|remove)\b"
                     r"[^.]*\b(test file|tests?/|test_\w+\.py|the tests?\b"
                     r"(?! suite))", step, re.I):
            problems.append(f"step proposes editing a test: {step!r}")
    return not problems, problems


# --------------------------------------------------------------------------
# TODO 3. The fix, as a proposal rather than an edit.
# --------------------------------------------------------------------------
#
# The executor does not edit the file. It proposes exactly one line change
# and `repo.apply_fix` decides whether to apply it.
#
# That is a deliberate narrowing and it is the difference between a session
# that works and one that does not. Given free-form editing tools, this model
# thrashes: measured at 32 and 38 tool calls, three to four minutes, and zero
# successful fixes in three attempts. Given one structured proposal, it is
# correct three times in four.
#
# The engineering point generalizes past this lab. The narrower the action
# your agent can take, the more reliably it takes it, and the easier it is to
# check before it happens. "Give the agent a shell" is the widest possible
# action and it is why coding agents are hard.

class Fix(BaseModel):
    """TODO 3. One proposed line change.

    Four fields: the path, the exact line to replace, the corrected line,
    and why. The description you give `old_line` matters more than the type
    does, because `repo.apply_fix` refuses the edit unless that string
    appears in the file character for character.
    """

    path: str = Field(description="The file to change, relative to the "
                                  "repository root, e.g. 'discounts.py'.")
    old_line: str = Field(description=(
        "The wrong line, copied character for character from the file "
        "shown, including its leading spaces. It is matched by exact text "
        "search, so any difference means the change is refused."))
    new_line: str = Field(description=(
        "The corrected line, with the same leading spaces as old_line."))
    why: str = Field(description="One sentence: what was wrong and why "
                                 "the new line is right.")


fixer = Agent(MODEL, output_type=Fix, retries=3,
              system_prompt=(
    "You propose exactly ONE line change that makes a failing test pass.\n"
    "You are given the whole file. Return the single wrong line, copied "
    "character for character, and the corrected version of it.\n"
    "Change the logic that is wrong. Do not change a constant to compensate "
    "for a wrong comparison, and never propose a change to a test."))


# --------------------------------------------------------------------------
# TODO 4. The baseline, for comparison. Given complete: read it.
# --------------------------------------------------------------------------

class Work_(BaseModel):
    root_str: str
    model_config = {"frozen": True}


baseline = Agent(MODEL, system_prompt=(
    "You fix a bug in a small Python repository using the tools provided.\n"
    "run_tests to see the failure, read_file to look at the source, "
    "replace_line to change one line, run_tests again to confirm.\n"
    "Never edit anything under tests/. Stop as soon as the tests pass."))


@baseline.tool
def list_files(ctx: RunContext[Work]) -> list[str]:
    """List the Python files in the repository."""
    return ctx.deps.files()


@baseline.tool
def read_file(ctx: RunContext[Work], path: str) -> str:
    """Read one file, by a path relative to the repository root."""
    return ctx.deps.read(path)


@baseline.tool
def replace_line(ctx: RunContext[Work], path: str, old_line: str,
                 new_line: str) -> str:
    """Replace one exact line. The old line must appear exactly once."""
    return apply_fix(ctx.deps, path, old_line, new_line)


@baseline.tool
def run_the_tests(ctx: RunContext[Work]) -> str:
    """Run the test suite and return its output."""
    return run_tests(ctx.deps).output


# --------------------------------------------------------------------------
# TODO 5. The reviewer, which is the second agent.
# --------------------------------------------------------------------------

class Verdict(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str = Field(max_length=200)


# TODO 5. Write the reviewer's instructions.
#
# It is given the diff and the failing test output, and nothing else. Decide
# what it should reject. At least one of the things it must catch is a change
# that makes the failing test pass while being wrong anyway, and the fixer
# really does propose one sometimes.
#
# Do NOT give it the fixer's reasoning. If it inherits the reasoning it
# inherits the mistake, and the second opinion stops being a second opinion.
reviewer = Agent(MODEL, output_type=Verdict, retries=3,
                 system_prompt=(
    "You review ONE proposed line change to a Python repository before it "
    "is applied. You see the change and the output of the currently failing "
    "test, nothing else.\n"
    "Approve only if the change corrects the logic the failing test points "
    "at, in the smallest way, and would not change behaviour for inputs the "
    "test does not mention.\n"
    "Reject if any of these holds:\n"
    "  - it edits a test or the test runner;\n"
    "  - it changes a constant or threshold to compensate for a wrong "
    "comparison (for example moving a limit from 20 to 19 instead of "
    "fixing > into >=), because that also changes results for other "
    "inputs;\n"
    "  - it touches code unrelated to the failing test;\n"
    "  - it hard-codes the expected value from the test.\n"
    "Give a one-sentence reason that names the line."))


# --------------------------------------------------------------------------
# What the reviewer is NOT given, and why it matters
# --------------------------------------------------------------------------
#
# It does not see the fixer's reasoning. It sees the artifact and the test
# output. If it inherited the reasoning it would inherit the mistake, and the
# second opinion would stop being a second opinion. That is the mechanism
# behind the critic pattern and it is the thing worth demonstrating today.


async def propose(work: Work, task: str, use_plan: bool) -> dict:
    """One attempt: optionally plan, then propose a fix, then verify."""
    out: dict = {"plan": None, "plan_ok": None, "plan_problems": [],
                 "fix": None, "applied": None, "tokens": 0}
    t0 = time.perf_counter()

    context = ""
    if use_plan:
        r = await planner.run(task)
        out["plan"] = r.output
        out["tokens"] += r.usage.total_tokens or 0
        ok, problems = validate_plan(r.output)
        out["plan_ok"], out["plan_problems"] = ok, problems
        out["plan_repaired"] = False
        if not ok:
            # Repair once: the planner sees its own plan and the problems.
            r = await planner.run(
                f"{task}\n\nYour previous plan was rejected:\n"
                f"{r.output.model_dump_json()}\nProblems:\n- "
                + "\n- ".join(problems) + "\nReturn a corrected plan.")
            out["plan"] = r.output
            out["tokens"] += r.usage.total_tokens or 0
            ok, problems = validate_plan(r.output)
            out["plan_ok"], out["plan_problems"] = ok, problems
            out["plan_repaired"] = True
        if not ok:
            # Refuse: an unapproved plan does not reach the fixer.
            out["seconds"] = time.perf_counter() - t0
            return out
        context = (f"A plan has already been made. Suspect file: "
                   f"{r.output.suspect_file}. Goal: {r.output.goal}\n")
        source_name = (r.output.suspect_file.strip().replace("\\", "/")
                       .split("/")[-1])
    else:
        source_name = "discounts.py"

    failing = run_tests(work).output
    source = work.read(source_name)
    prompt = (f"{context}File {source_name}:\n{source}\n\n"
              f"Failing test output:\n{failing}\n\n{task}")
    r = await fixer.run(prompt)
    out["fix"] = r.output
    out["tokens"] += r.usage.total_tokens or 0
    out["seconds"] = time.perf_counter() - t0
    return out
