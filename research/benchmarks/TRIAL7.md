# Cycle 7 · Repeated navigation tasks

## What varied

In the [first pilot](TRIAL6.md), switching from cycle 5 to cycle 6 coincided
with a 6.0% increase in visible tokens. In fresh sessions on the same four
questions the sign reversed, with a 6.3% decrease. Across both rounds the
difference was −0.5%. There is no reliable estimate of a general agent cost
change from four repeated questions.

We also tested an explanation aid. A path can include small, verified
windows around its call sites. This arm used the cycle 6 graph with the
source option from `5fade6e`. We kept the guide identical and enabled
`--path-source` in the [gateway](trial.py). It adds `focus="source"` to
plain path requests, logging and counting the argument. This measures the
effect of receiving excerpts. Agent discovery of the option remains open.

| Four questions per session group | Calls | Visible tokens | Blind score |
| --- | ---: | ---: | ---: |
| Cycle 5, first pilot | 19 | 20,292 | 12/12 |
| Cycle 5, repeat | 20 | 22,882 | 12/12 |
| Cycle 6, first pilot | 17 | 21,516 | 12/12 |
| Cycle 6, repeat | 18 | 21,445 | 12/12 |
| Caller excerpts, first pass | 14 | 17,373 | 12/12 |
| Caller excerpts, repeat | 19 | 23,370 | 12/12 |

| Two runs per task | Cycle 5 | Cycle 6 | With excerpts |
| --- | ---: | ---: | ---: |
| Deletion | 5,902 / 6,462 | 4,395 / 4,821 | 4,000 / 3,933 |
| Cancellation | 5,891 / 5,536 | 5,678 / 5,912 | 4,195 / 7,576 |
| Stale policy | 3,856 / 5,632 | 6,001 / 5,774 | 4,495 / 7,147 |
| Reversed claim | 4,643 / 5,252 | 5,442 / 4,938 | 4,683 / 4,714 |
| Combined visible tokens | 43,174 | 42,961 | 40,743 |
| Combined requests | 39 | 35 | 33 |

All six path attempts in the excerpt arm found the requested routes.
Neither reversed-claim session in that arm requested a path. One of those
sessions submitted an invalid line request and recovered. Its cost is
included. In the cancellation and policy repeats, the agent continued
inspecting source after a successful path. The aggregate 5.2% saving
relative to cycle 6 is smaller than the variation between passes.
Keep the feature opt-in for questions about arguments and control flow.

## Matched requests

We replayed all 107 recorded requests in order under each engine, adjusting
only the path focus for the excerpt treatment. This holds the model's choices
fixed, even when a different result might have changed its next action.
All 107 original replies reproduced byte for byte on their respective arms.
All 22 route requests missed on cycle 5 and succeeded on cycle 6.

| Same requests | Replies | Arguments and replies |
| --- | ---: | ---: |
| Cycle 5 | 108,452 | 112,059 |
| Cycle 6 | 118,505 | 122,112 |
| Cycle 6 with excerpts | 122,901 | 126,596 |
| Integrated cycle 7 with excerpts | 122,909 | 126,604 |

The more informative cycle 6 replies cost 9.3% more tokens given fixed
requests. The observed task totals also reflect how agents select their
next requests. Of 33 live excerpt-arm requests, 32 returned identical bytes
on the integrated build. One orientation changed secondary matches while
retaining both requested handles. The [separate fixed replay](../context/PATH7.md)
covers the cost of obtaining every site window explicitly.

## Protocol and limits

The original eight trials and 16 new ones used fresh GPT-6.1 Terra xhigh
sessions and the same [rubric, source key and visible-token accounting](TRIAL6.md#protocol).
The first 12 new answers were shuffled together for a fresh blind judge.
A second judge scored the four additional excerpt answers with no arm labels.
Agents used only the local gateway and had up to eight tool requests.
No hidden reasoning, provider billing, wrapper tokens or external CLI
telemetry were counted. The measured questions are known positive paths
and one reversed claim in a single snapshot. All scores reached the ceiling.
A future study needs harder held-out tasks and independent projects.
