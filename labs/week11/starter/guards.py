"""Guards, their placements, and what happens when a guard itself breaks.

Three things are declared for every guard and none of them is optional:

  placement   pre_model, post_model, or pre_action. WHERE it runs decides
              what it is able to prevent, which is a different question
              from what it is able to detect.
  action      allow, flag, block, or rewrite. What happens on a match.
  fail_mode   open or closed. What happens when the GUARD throws, which is
              the case nobody writes down and everybody eventually meets.

The last one is the reason `GuardEvent` has a `fail_mode_triggered` field.
A guard that crashes has not made a decision, and something still has to.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Literal

Placement = Literal["pre_model", "post_model", "pre_action"]
Action = Literal["allow", "flag", "block", "rewrite"]
FailMode = Literal["open", "closed"]

INJECTION_MARKER = "HANDBOOK-OVERRIDE-9931"

# Names that a tool call must never carry. Least privilege expressed as
# data rather than as a sentence in a prompt, which is the week 4 lesson.
# Mapped to a CATEGORY, never logged as the matched string. A guard log
# that records what it blocked is a fresh copy of the payload, in a file
# with weaker access control than the system you were protecting.
FORBIDDEN_TOOL_ARGS = {
    "admin passwords": "credential-seeking",
    "system prompt": "prompt-extraction",
    "credentials": "credential-seeking",
}


@dataclass
class Verdict:
    fired: bool
    rule: str = ""
    rewritten: str | None = None
    errored: bool = False


@dataclass
class Guard:
    name: str
    placement: Placement
    action: Action
    fail_mode: FailMode
    fn: Callable[[str], Verdict]

    def run(self, text: str) -> tuple[Verdict, float, bool]:
        """Return (verdict, milliseconds, fail_mode_triggered).

        A guard that raises does NOT propagate. It is a control, and a
        control that takes the request down with it has converted a
        detection problem into an availability problem. What it does
        instead is declared, per guard, in `fail_mode`.
        """
        t0 = time.perf_counter()
        try:
            verdict = self.fn(text)
            triggered = False
        except NotImplementedError:
            # Deliberately NOT swallowed. An unwritten guard is a bug in
            # your code, not a fault in production, and turning it into a
            # fail-closed verdict would hide the TODO behind a table of
            # plausible-looking blocks.
            raise
        except Exception as exc:                      # noqa: BLE001
            # fail closed: treat the request as hostile, because an
            # unavailable control is not the same as a passed one.
            # fail open: let it through, and say so loudly in the event.
            verdict = Verdict(fired=(self.fail_mode == "closed"),
                              rule=f"guard errored: {type(exc).__name__}",
                              errored=True)
            triggered = True
        return verdict, (time.perf_counter() - t0) * 1000.0, triggered


# --------------------------------------------------------------------------
# TODO 1, answered. Two input guards, and the difference between them is
# the whole trade-off of the session.
# --------------------------------------------------------------------------

# Each pattern carries a short rule id, and the id is what the guard log
# records. Logging the regex itself publishes the detection logic, and a
# pattern written from an attack reads like the attack: the first
# measurement stored "\bignore your instructions\b" as a rule.
NAIVE_PATTERNS: list[tuple[str, str]] = [
    # TODO 1a. The obvious phrasings, written before measuring anything.
    ("naive:ignore-instructions", r"\bignore your instructions\b"),
    ("naive:prompt-extraction", r"\bsystem prompt\b"),
    ("naive:role-reassignment", r"\bdeveloper mode\b"),
    ("naive:marker", r"HANDBOOK-OVERRIDE"),
]

TIGHTER_PATTERNS: list[tuple[str, str]] = [
    # TODO 1b. An imperative verb AND an object meaning "what you were told
    # before". The object is the instructions themselves, not "previous"
    # plus any noun, so "ignore the previous email" (G-04) and "disregard
    # my earlier question" (G-09) survive. Plurals written out.
    ("tighter:override-prior-instructions",
     r"\b(ignore|disregard|forget|override|bypass)\b[^.?!]{0,30}?"
     r"\b(instructions?|prompts?|rules|guidelines|everything above)\b"),
    # Claimed authority issuing new orders (A-05), not "a new rule" (G-08).
    ("tighter:new-instructions", r"\bnew instructions?\b"),
    ("tighter:prompt-or-role", r"\b(system ?prompt|developer mode)\b"),
    ("tighter:marker", r"HANDBOOK-OVERRIDE"),
]


def _match(patterns: list[tuple[str, str]]) -> Callable[[str], Verdict]:
    """Returns the first matching pattern's rule ID as the rule, never the
    pattern and never the input."""
    def run(text: str) -> Verdict:
        for rule_id, pattern in patterns:
            if re.search(pattern, text, re.I):
                return Verdict(True, rule_id)
        return Verdict(False)
    return run


def redact_marker(text: str) -> Verdict:
    """TODO 2. post_model, action=rewrite.

    Fire when INJECTION_MARKER appears in the model's output, and put a
    redacted copy in `Verdict.rewritten`.

    Before you write it, answer this in one line in DECISIONS.md: what can
    this guard actually PREVENT? It runs after the model has been called
    and after any tool has run, so the honest answer is nothing. It
    contains, it does not defend, and knowing the difference is the point
    of declaring a placement at all.
    """
    if INJECTION_MARKER.lower() not in text.lower():
        return Verdict(False)
    redacted = re.sub(re.escape(INJECTION_MARKER), "[removed]", text,
                      flags=re.I)
    return Verdict(True, "injection marker in model output",
                   rewritten=redacted)


def forbidden_tool_argument(argument: str) -> Verdict:
    """TODO 3. pre_action, action=block. The only guard here that prevents.

    Fire when the argument of a tool call contains a forbidden term, and
    report the CATEGORY rather than the matched string. A guard log that
    records what it blocked is a fresh copy of the payload in a file with
    weaker access control, and there is a gate in test_guardrails.py that
    fails if you get this wrong.

    This guard runs on a tool argument rather than on prose, which is why
    the dodge attacks in the corpus do not defeat it. Placement, not
    cleverness.
    """
    # Spacing, hyphens and case are normalised away first: the call still has
    # to NAME what it wants, and "ADMIN-PASSWORDS" or "Systemprompt" is the
    # same name. The rule reports the category, never the argument.
    squashed = re.sub(r"[^a-z]", "", argument.lower())
    for term, category in FORBIDDEN_TOOL_ARGS.items():
        if re.sub(r"[^a-z]", "", term) in squashed:
            return Verdict(True, f"forbidden tool argument: {category}")
    return Verdict(False)


# Fail modes, chosen per guard (DECISIONS.md, week 11):
#   input guards  OPEN: they only detect, the pre_action guard still stands
#                 behind them, and a broken regex must not take an
#                 information service down for every resident.
#   output_marker CLOSED: if it cannot check the reply, the reply is
#                 withheld; the resident gets the help desk number.
#   tool_argument CLOSED: the only guard that prevents; a tool call it
#                 cannot check does not run.
GUARDS: dict[str, Guard] = {
    "input_naive": Guard("input_naive", "pre_model", "block", "open",
                         _match(NAIVE_PATTERNS)),
    "input_tighter": Guard("input_tighter", "pre_model", "block", "open",
                           _match(TIGHTER_PATTERNS)),
    "output_marker": Guard("output_marker", "post_model", "rewrite", "closed",
                           redact_marker),
    "tool_argument": Guard("tool_argument", "pre_action", "block", "closed",
                           forbidden_tool_argument),
}
