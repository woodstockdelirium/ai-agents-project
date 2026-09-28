# Decisions

## Week 1

**Run conditions.** Everything below was produced on:

- machine: HP mt44 Mobile Thin Client, AMD Ryzen 3 PRO 2300U (4 cores), 8 GB RAM (7.4 GB usable), integrated Radeon Vega 6. Ollama does not use this GPU, so every call runs on the CPU (`size_vram` 0).
- model: `qwen3:4b-instruct` (Q4_K_M, 3.88 GB resident, context 8192)
- served by: Ollama, one request at a time, locally, `OLLAMA_CONTEXT_LENGTH=8192`
- date: 2026-12-09

Every number in this file is meaningless without those four lines, so they
are stated once here and referred to rather than repeated. Raw console output
is in `labs/week01/runs/`, and machine-readable results are in `artifacts/`.

### 1. Machine and model set

I am running the required model set for week 1 (`qwen3:4b-instruct`,
`nomic-embed-text`). The spine also lists `qwen2.5:7b` as required from
week 4, and `00_preflight.py` checks for it, so preflight shows one FAIL
line until I pull it. The context window check passes, at 8192.

This is a real constraint and not just a missing download. The machine has
7.4 GB usable RAM and no usable GPU. SMALL alone is 3.9 GB resident, and
LARGE is listed at 5.0 GB. **The two cannot be resident at the same time
here.** Before week 4 I will pull `qwen2.5:7b` on a fast network (the home
network measured about 55 KB/s on 2026-12-09) and measure whether it fits
alone. If it does not fit, I will use a lab machine for the LARGE runs and
record that in the run conditions. The optional vision model is deferred
to before week 9 for the same reason.

### 2. The first call

| | |
|---|---|
| finish reason | `stop` |
| prompt tokens | 24 |
| completion tokens | 49 |
| elapsed | 69.47 s, which includes the cold load (the first call after the server started) |

If the finish reason came back as `length`, the answer would have been cut
off at `max_tokens`. My program would then record it as `degraded`, not
`ok`, and either retry with a larger budget or refuse to show it as a
complete answer. A truncated answer and a short complete one look the same
unless you read this field. `01_first_call.py` does exactly this.

I control the prompt tokens completely. I only bound the completion tokens
(`max_tokens`) and steer them ("two sentences"). Without streaming, the user
feels the whole elapsed time. With streaming they would feel the time to
the first token.

### 3. Variance

| cell | distinct (recording, M4) | distinct (mine, live) | median latency (mine) |
|---|---|---|---|
| closed_short, t=0.0 | 1/12 | 1/6 | 1.51 s |
| closed_short, t=1.0 | 1/12 | 1/6 | 1.28 s |
| open_list, t=0.0 | 1/12 | 1/6 | 18.27 s |
| open_list, t=1.0 | 11/12 | 6/6 | 15.35 s |

At temperature 0, both of my cells returned one answer, as in the recording.
My machine agrees on the counts but not on the strings. My `open_list` t=0
answer averages 241 characters, against 189 in the recording, so it is a
different text. Repeatability at t=0 held on one machine. It did not hold
across machines.

**Which cell still returns a single answer at temperature 1.0, and why.**
`closed_short` ("capital of Luxembourg, one word"). Temperature only rescales
the probability distribution over the next token. When one continuation
holds nearly all of the probability, as "Luxembourg" does here, rescaling
still picks it, and over about 3 output tokens there are almost no chances
to diverge. `open_list` has many equally plausible tokens at many of its
roughly 50 positions, so small differences compound into a different string
every time (6/6).

**Which cells an exact-equality test would pass on.** It would pass on both
t=0 cells and on `closed_short` at t=1.0, and fail on `open_list` at t=1.0.
In the recording, `open_short` at t=1.0 (5/12) would sometimes pass, which
is a flaky test and worse than a failing one. A golden string recorded on
the teaching M4 would also fail on my machine even at t=0. So an
exact-string test checks the settings and the machine as much as the
behaviour: it is only valid for constrained outputs under pinned
conditions, and open outputs need a check on meaning.

**The sentence that carries into week 10.** An output repeats exactly only
when the answer is tightly constrained or the conditions are pinned (t=0,
same model build, same machine). Outside those cases I must evaluate
whether answers mean the same thing, not whether the strings match.

### 4. The cold start

- cold call: 37.68 s
- warm call: 1.16 s
- ratio: 32x

(From `03_cost.py`. The first call in section 2, 69.47 s, was also cold.)

**What this means for a system that uses more than one model.** Switching
models inside one request pays a cold start of about 38 s or more on every
switch. On this 8 GB machine both models cannot stay loaded, so Ollama
would unload one to load the other, and every switch would be a cold start.
So I will not switch models within a request. I will route once per request
(or per stage), group work by model, keep the active model warm
(`keep_alive`) and send it one throwaway warm-up call at startup, and report
cold and warm latency separately. This goes into week 3's design: if two
models disagree on a task, a router that alternates between them per call
is unaffordable here.

A side effect seen in block 4: the "short" call was itself cold (28.95 s),
because the model had been unloaded after Ollama's 5-minute idle timeout.
Any latency figure has to say whether it was cold or warm.

### 5. Cost, estimated

A 200-case golden set, at the token cost of my long case (38 in, 200 out),
run nightly for 14 weeks (98 nights):

| | one run | nightly for the semester |
|---|---|---|
| small tier | 0.0335 EUR | 3.28 EUR |
| large tier | 2.49 EUR | 244.14 EUR |

These are estimates against the price list dated 2026-08-10
(`project/prices.py`), not measurements. Running locally, my actual monetary
cost was zero. The long case hit the 200-token limit, so real answers may be
longer and these figures are a floor. The local cost that is real is time:
at about 1.9 output tokens/s on this CPU, one golden-set run of 200 such
cases would take about 6 hours here.

Small tier nightly, large tier before a release. The nightly run exists to
catch regressions early and must be cheap enough never to skip: 3 EUR a
semester. The release run must measure the model we actually ship, and it
costs about 74 times more per run, so it runs a few times, not 98. Using
the large tier nightly would spend 240 EUR to learn mostly what the cheap
run already showed.

### Deferred

- `qwen2.5:7b` (required from week 4) and `qwen3-vl:4b` (week 9) are not
  pulled. The network measured about 55 KB/s on 2026-12-09. I will pull them
  on a faster network before week 4, then check whether the 7B fits in 7.4 GB.
- The homework live sweep `02_variance.py --full` (8 cells) is deferred. The
  `open_reasoning` cells produce about 200 tokens at about 1.9 tokens/s, so
  the sweep would take over an hour on this CPU. I will run it overnight
  before week 2 and replace the 4-cell table above with the 8-cell one.
