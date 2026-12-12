# Cycle 9 · Selective path excerpts in live sessions

Keep the existing opt-in all-hop source mode. Last-hop excerpts alone
cost **six more calls** and **498 additional visible tokens** across the
six questions. Both arms scored 17/18.

| Question | All calls | Last calls | All tokens | Last tokens | All points | Last points |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| py_owner | 4 | 8 | 6,425 | 6,169 | 3 | 3 |
| ts_media | 3 | 3 | 5,026 | 3,583 | 3 | 2 |
| py_legacy | 4 | 5 | 8,525 | 10,691 | 3 | 3 |
| ts_rename | 3 | 4 | 4,857 | 4,857 | 3 | 3 |
| ts_top | 2 | 2 | 4,080 | 4,067 | 2 | 3 |
| py_marker | 3 | 3 | 4,926 | 4,970 | 3 | 3 |
| Total | 19 | 25 | 33,839 | 34,337 | 17 | 17 |

## What changed

The [fixed replay](../context/PATH9.md) saved 12.2% by projecting only
the last caller window, but recovering every omitted caller cost 9.0%
more than all-hop excerpts. In live sessions the last-hop solver for
`py_owner` made four line requests and a second path request. Both arms
identified the correct scenario. A shorter route can miss the relevant
conditional branch entirely.

The largest saving was on `ts_media`, where the last-hop answer omitted
the authority short circuit before the UNC check. The all-hop answer on
`ts_top` missed the strict insertion predicate. Neither solver called
path on that task or on `py_marker`. On two other tasks the last-hop
solver had already spent more calls before asking for the route. One
session per task per arm cannot separate those planning choices from
the effect of losing an excerpt. The result gives no reason to switch
defaults or expose a new mode.

## Protocol

Repeat the [cycle 8 questions and blind rubric](TRIAL8_KEY.md) on the
same frozen source trees. Both arms used `db15689` and the same guide,
with `--path-source` in the [gateway](trial.py). The treatment replaces
`trial.synapse_inspect` with [selective_inspect](../context/path9.py)
before running `trial.main()`. It projects the response after budgeting.
Sixteen gateway and projection checks passed before the trial.

We used twelve fresh native Codex agent sessions with GPT-6.1 Terra
xhigh and an eight-call limit. A separate blind judge scored randomized
anonymous answers before joining costs. The two arms used 30,876 and
31,223 response tokens respectively. The table counts guide, question,
arguments, outputs and answer with o200k_base, excluding private reasoning,
transport and cache accounting. All 44 requests replayed byte for byte
on the integrated build using their respective projections.
