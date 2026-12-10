# Remerbaach help desk: an AI agent built and verified over twelve weeks

The semester project for **BPINFOR-132, Designing, Verifying, and Shipping AI
Agents** (University of Luxembourg). One system, built in weekly increments:
a help desk agent for Remerbaach, a fictional Luxembourg commune. It routes a
resident's message, extracts service requests, answers questions from a
handbook with tools, remembers residents across conversations, retrieves from
a document corpus, asks a person before anything irreversible, reads invoices,
and is measured, guarded and red-teamed.

Everything runs locally on Ollama. No API key, no hosted model. All documents,
residents, fees and invoices are synthetic and say nothing about Luxembourg.

**The design decisions, with the measurement behind each, are in
[`DECISIONS.md`](DECISIONS.md).** That file is the real report. This README
only says where things are and how to run them.

## Repository layout

| Path | What it is |
| --- | --- |
| `app/` | The application: one package, one stage per week (see below) |
| `project/` | The course-provided spine: trace and artifact contracts, model roles, replay fixtures, `verify` ([its own README](project/README.md)) |
| `labs/weekNN/` | Each week's practical: the course starter, my completed TODOs, and `runs/` with the console output of every measurement |
| `artifacts/` | What the system writes: `traces.jsonl` (every run), `goldset.json` (58 cases), `guard_events.jsonl`, `findings.json`, and each week's results |
| `corpus/` | The ten synthetic commune documents behind retrieval (week 7) |
| `tests/` | The spine's own tests |
| `DECISIONS.md` | One section per week: conditions, numbers, decisions, deferrals |

## Setup

```bash
python -m venv .venv
.venv/Scripts/activate              # Windows; on macOS/Linux: source .venv/bin/activate
pip install -e .
pip install openai "pydantic-ai-slim[openai]" chromadb langgraph \
    langgraph-checkpoint-sqlite pillow pytest
pip install --pre "mcp==2.0.0rc1"   # week 6, the MCP server

ollama pull qwen3:4b-instruct
ollama pull nomic-embed-text
# Context window: 8192, set before starting Ollama (week 1)
setx OLLAMA_CONTEXT_LENGTH 8192     # Windows; macOS/Linux: OLLAMA_CONTEXT_LENGTH=8192 ollama serve
```

Week 10's judge also needs `pip install "deepeval>=4.1,<5" ollama`.

## Running it

```bash
python -m app.run --stages                       # which stages are built
python -m app.run "My bin was not collected."    # one request, one trace
python -m app.run --subject "A. Muller" "When is my bin collected?"
python -m app.run --batch --repeat 2             # the gold set, unattended (about 3 h on a CPU)
python -m app.graph pending                      # approvals waiting for a person
python -m app.graph resume <thread> approve|reject|edit [field=value]
```

The MCP server (week 6) refuses every call without a key:

```bash
MEMORY_DESK_KEYS="<token>:helpdesk-a" python -m app.mcp_server
```

## Checking it

```bash
python -m project.verify                          # every artifact against its contract
python -m pytest tests -q                         # the spine, 17 tests
cd labs/week10/starter && python -m pytest -q     # evaluation gates, 9
cd labs/week11/starter && python -m pytest -q     # guardrail gates, 8
cd labs/week12/starter && python -m pytest -q     # security regression tests, 7
```

None of these needs a model, and each suite runs in under a second.

## What each week added

| Week | Stage | In the application | Measured |
| --- | --- | --- | --- |
| 1 | the first call, variance, cost | | live |
| 2 | structured extraction | `app/extractor.py` (few-shot prompt) | live |
| 3 | router and specialists | `app/routes.py`, `app/router.py` | live |
| 4 | tool loop with caps | `app/agent.py`, `app/tools.py` | live |
| 5 | planner and plan validator | `app/agents.py` (reviewer off by decision) | live |
| 6 | memory, MCP server, handles | `app/memory.py`, `app/mcp_server.py` | live |
| 7 | dense retrieval | the body of `MemoryStore.search` | live |
| 8 | retries, fallback, approval gate | `app/retry.py`, `app/graph.py` | offline harness, live app |
| 9 | vision, checks, code triage | `app/vision.py`, `app/checks.py` | **course recording** (vision model not installable here) |
| 10 | evaluation harness and judge | `labs/week10` | live |
| 11 | guardrails | `labs/week11` (not yet in `app/`) | offline |
| 12 | red team, findings | `labs/week12`, `artifacts/findings.json` | offline |

## Known limitations

Recorded with reasons in `DECISIONS.md`:

- **Hardware.** Everything ran on an 8 GB, CPU-only laptop. `qwen2.5:7b`
  (weeks 4 and 5 in the brief) does not fit beside the 4B model, so every
  stage uses `qwen3:4b-instruct`. `qwen3-vl:4b` could not be installed, so
  week 9's numbers are the course's recording, replayed.
- **The guards** (week 11) run in the lab pipeline and are not yet wired
  into `app/pipeline.py`.
- **`ok` is not "correct".** The application's outcome says a run completed;
  some completed runs are wrong answers, and week 10 says which.
- **Five red-team findings are accepted residual risks**, each with a revisit
  condition (`labs/week12/red_team_report.md`).
