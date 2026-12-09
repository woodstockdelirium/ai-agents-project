"""Stage: the planner and the reviewer. Written for this application in
week 8, from the week 5 pattern (labs/week05/starter/agents.py).

What carries over from week 5, and what was decided there:

  * The plan schema stays FLAT, `Plan(goal, steps: list[str])`, without
    week 5's `suspect_file`, which named a file in the toy repository.
  * `validate_plan` is free and runs before anything else. It now checks
    the steps against the tools the agent actually has (`tools.REGISTRY`)
    instead of week 5's KNOWN_FILES.
  * On a failed check the planner gets ONE repair, then the plan is
    refused (week 5, DECISIONS.md entry 2). `make_plan` does the repair;
    the pipeline validates again and refuses if it still fails.
  * The reviewer is a deliberate pass-through. Week 5 measured it (DECISIONS
    .md, week 5, entry 5): three approvals in three runs, all of correct
    fixes, at about 3x the planner's tokens. It bought nothing, so it is not
    shipped. `review` returns None, which the pipeline reads as "not
    reviewed", never as an approval. The @stub marker is removed because
    this is a design decision, not a skipped week.

All agents run on qwen3:4b-instruct: qwen2.5:7b does not fit on this
machine beside the 4B (DECISIONS.md, weeks 4 and 5).
"""

from __future__ import annotations

import os
import re
from typing import Literal

from pydantic import BaseModel, Field

from project.models import SMALL, pydantic_ai_model

from .tools import REGISTRY

MODEL_NAME = SMALL.name

# Verbs that would need a tool this agent does not have. Its tools only read
# (search_services) and compute; a plan that writes, sends or pays has
# planned an action nobody can take, or one that should go through the
# week 8 approval gate instead.
_ACTIONS = re.compile(r"\b(submit|send|email|pay|book|delete|update the|"
                      r"register the resident|log a ticket)\b", re.I)
_TOOLISH = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")


class Plan(BaseModel):
    goal: str
    steps: list[str] = Field(
        description="One to six short steps, in order, one sentence each. "
                    "Name a tool exactly when a step uses one.")


class Verdict(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str = Field(max_length=200)


_PLANNER_PROMPT = (
    "You plan how a help desk agent will answer one question from a resident "
    "of Remerbaach, a Luxembourg commune. You have NO tools and must not "
    "answer the question: you write a short plan a person can read before "
    "anything runs.\n"
    "The agent will have exactly these tools:\n"
    "  search_services  search the commune handbook for fees, opening hours, "
    "forms, procedures and contact details\n"
    "  compute          evaluate one arithmetic expression\n"
    "Write between one and six steps. Name a tool exactly as above when a "
    "step uses it. If no handbook fact and no arithmetic is needed, one step "
    "that answers directly is enough. The agent cannot submit, send, pay or "
    "change anything.")

_planner = None


def _get_planner():
    global _planner
    if _planner is None:
        os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
        from pydantic_ai import Agent
        _planner = Agent(pydantic_ai_model(SMALL), output_type=Plan, retries=3,
                         system_prompt=_PLANNER_PROMPT)
    return _planner


def validate_plan(plan: Plan) -> tuple[bool, list[str]]:
    """Three free checks against the tools the agent actually has."""
    problems: list[str] = []
    if not 1 <= len(plan.steps) <= 6:
        problems.append(f"{len(plan.steps)} steps; a help desk answer needs "
                        f"between 1 and 6")
    for step in plan.steps:
        for name in _TOOLISH.findall(step):
            if name not in REGISTRY:
                problems.append(f"step names a tool that does not exist: "
                                f"{name!r} (tools: {sorted(REGISTRY)})")
        if _ACTIONS.search(step):
            problems.append(f"step needs an action the agent cannot take: "
                            f"{step!r}")
    return not problems, problems


def make_plan(question: str) -> Plan:
    """Plan, validate for free, and repair once (week 5's policy)."""
    planner = _get_planner()
    try:
        plan = planner.run_sync(question).output
    except Exception as exc:                              # noqa: BLE001
        # Week 10: on T-08, REQ-09 and the week 5 coding cases the planner's
        # structured output failed outright ('Exceeded maximum output
        # retries') and the run ended as an unhandled error. A planner that
        # cannot plan is a refusal, not a crash: an empty plan fails
        # validate_plan, and the pipeline refuses with the help desk number.
        return Plan(goal=f"planner failed: {type(exc).__name__}", steps=[])
    ok, problems = validate_plan(plan)
    if ok:
        return plan
    try:
        repaired = planner.run_sync(
        f"{question}\n\nYour previous plan was rejected:\n"
        f"{plan.model_dump_json()}\nProblems:\n- " + "\n- ".join(problems)
        + "\nReturn a corrected plan.").output
    except Exception as exc:                              # noqa: BLE001
        return Plan(goal=f"planner failed: {type(exc).__name__}", steps=[])
    return repaired       # the pipeline validates again and refuses if bad


def review(question: str, answer: str,
           evidence: list[str]) -> Verdict | None:
    """Not reviewed, by decision (week 5, entry 5). None, never approve."""
    return None
