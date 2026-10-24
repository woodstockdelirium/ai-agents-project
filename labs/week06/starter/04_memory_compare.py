"""Memory off against memory on: tokens and turns (DECISIONS.md entry 4).

    python mcp_server.py &          # memory is reached over MCP
    python 04_memory_compare.py

The brief asks for this comparison and ships no script for it, so this one
is mine. One resident, a second conversation, and a question whose answer
the resident gave in an earlier one:

  session 1 (setup)  the resident's bin is remembered through MCP `remember`
  session 2          "which bin do I have, and how often is it collected?"

memory off  the agent has no tools. When it asks, a scripted resident
            repeats the details, and that costs a turn.
memory on   the agent has one tool, `recall`, which calls the MCP server
            over HTTP (revision 2026-07-28, stateless).

A run is finished when the answer states the bin size and the frequency.
A turn is one message from the resident. Three runs per condition.
"""

from __future__ import annotations

import asyncio
import importlib.util
import re
import sys
import time
from pathlib import Path

from pydantic_ai import Agent

from project.models import SMALL, pydantic_ai_model
from project.trace import TraceRecorder, local_conditions, write_json

_spec = importlib.util.spec_from_file_location(
    "client_mod", Path(__file__).with_name("01_mcp_client.py"))
_client = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_client)
call, text_of = _client.call, _client.text_of

SUBJECT = "A. Muller"
QUESTION = ("Hello, it is A. Muller again. I have to fill in the waste "
            "collection form: which bin size do I have, and how often is it "
            "collected?")
RESIDENT_REPLY = "It is the 240 litre bin, collected fortnightly."
MAX_TURNS = 3
RUNS = 3

SYSTEM = (
    "You are the help desk of Remerbaach, a Luxembourg commune. The resident "
    f"you are talking to is {SUBJECT}. Answer in under sixty words. Never "
    "guess a resident's personal details: if you do not know them, ask the "
    "resident.")
SYSTEM_ON = SYSTEM + (
    " You can look up what this resident told the help desk in earlier "
    "conversations with the recall tool; use it before asking them.")

model = pydantic_ai_model(SMALL)
agent_off = Agent(model, system_prompt=SYSTEM)
agent_on = Agent(model, system_prompt=SYSTEM_ON)


@agent_on.tool_plain
async def recall(query: str) -> list[str]:
    """Remembered facts about the current resident that match the query,
    newest first. An empty list means nothing is remembered: ask."""
    result = await call(8000, "recall", subject=SUBJECT, query=query, k=3)
    content = getattr(result, "structured_content", None) or {}
    if isinstance(content, dict) and "result" in content:
        return content["result"]
    return [text_of(result)]


def finished(answer: str) -> bool:
    a = answer.lower()
    return "240" in a and bool(re.search(r"fortnight|every two weeks|"
                                         r"every 2 weeks|biweekly|bi-weekly", a))


async def one_run(memory: bool, index: int) -> dict:
    agent = agent_on if memory else agent_off
    rec = TraceRecorder(week=6, case_id=f"memory-{'on' if memory else 'off'}"
                                        f"-run{index}",
                        conditions=local_conditions(SMALL.name,
                                                    memory=memory),
                        user_input=QUESTION)
    history, tokens, requests, turns = None, 0, 0, 0
    message, answer = QUESTION, ""
    t0 = time.perf_counter()
    while turns < MAX_TURNS:
        turns += 1
        with rec.step("model", SMALL.name) as step:
            r = await agent.run(message, message_history=history)
            usage = r.usage
            step.tokens(usage.input_tokens, usage.output_tokens)
        tokens += usage.total_tokens or 0
        requests += usage.requests
        history, answer = r.all_messages(), r.output
        if finished(answer):
            break
        message = RESIDENT_REPLY        # the resident has to say it again
    done = finished(answer)
    rec.finish(output=answer, outcome="ok" if done else "degraded",
               turns=turns, tokens=tokens, requests=requests)
    row = {"memory": memory, "run": index, "finished": done, "turns": turns,
           "requests": requests, "tokens": tokens,
           "seconds": round(time.perf_counter() - t0, 1), "answer": answer}
    print(f"  memory {'on ' if memory else 'off'} run {index}: turns {turns}, "
          f"requests {requests}, tokens {tokens}, finished {done}\n"
          f"    {answer[:160]!r}", flush=True)
    return row


async def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    # Session 1: what the resident told the help desk earlier.
    fact = text_of(await call(8000, "remember", subject=SUBJECT, kind="waste",
                              fact="240 litre bin, collected fortnightly"))
    print(f"session 1: remembered {fact}\n")
    rows = []
    try:
        for i in range(1, RUNS + 1):
            rows.append(await one_run(False, i))
            rows.append(await one_run(True, i))
    finally:
        await call(8000, "forget", handle=fact)

    print(f"\n{'':<12}{'finished':>9}{'turns':>7}{'requests':>10}"
          f"{'tokens':>8}{'seconds':>9}   (means over {RUNS} runs)")
    summary = {}
    for memory in (False, True):
        g = [r for r in rows if r["memory"] == memory]
        m = {k: sum(r[k] for r in g) / len(g)
             for k in ("turns", "requests", "tokens", "seconds")}
        m["finished"] = sum(r["finished"] for r in g)
        summary["on" if memory else "off"] = m
        print(f"{'memory ' + ('on' if memory else 'off'):<12}"
              f"{m['finished']:>6}/{len(g)}{m['turns']:>7.1f}"
              f"{m['requests']:>10.1f}{m['tokens']:>8.0f}{m['seconds']:>9.1f}")
    write_json("artifacts/week06_memory_compare.json",
               {"model": SMALL.name, "runs": RUNS, "summary": summary,
                "rows": rows})
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
