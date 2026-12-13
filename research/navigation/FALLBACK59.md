# Cycle 59 · What to keep after an unsuccessful path query

Test **both sources, all one-hop sites, no new hint** first in a
live comparison. This offline projection reduced the fallback cost by
35.97% and total reply tokens by 18.12%. The [cycle 58 exact-name
client](ORIENT58.md) and this projection together saved 29.23% of
the original total. Keep the public tool unchanged until follow-up
behavior is measured.

## Workload and accounting

Start with 13,033 pairs. The original client attempted 6,849 path
queries that returned `not-found`. Each triggered an ordinary inspection
of the start and destination. The [capture](capture59.py) rebuilt those
responses, then another 593 misses exposed by exact-name orientation.
It checked order, baseline calls, statuses, writer, and downstream
response costs against the frozen traces. The [scorer](fallback59.py)
charges each standalone response in `o200k_base`. No transport, model,
request or tool-schema tokens are included. No model chooses whether
to inspect again in this replay.

Keep orientation fixed here. Each arm uses 34,966 calls except the
no-fallback control, which uses 28,117. A site replaces the ordinary
response only when the [original weak-site rule](CONTEXT57.md) returned
a verified source excerpt. Otherwise that arm pays for the full reply.

| Fallback | Fallback tokens | All tokens | First hop located | All hops located | Lost / gained complete sets of lines |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full | 14,108,864 | 28,003,835 | 6,776 | 2,091 | 0 / 0 |
| None | 0 | 13,894,971 | 0 | 0 | 2,091 / 0 |
| Site alone when available | 13,031,458 | 26,926,429 | 6,491 | 1,670 | 421 / 0 |
| Directed with hint | 6,379,060 | 20,274,031 | 6,778 | 2,167 | 43 / 119 |
| Both directions, start source with hint | 7,949,823 | 21,844,794 | 6,778 | 2,210 | 0 / 119 |
| Both directions, both sources with hint | 9,058,200 | 22,953,171 | 6,778 | 2,210 | 0 / 119 |
| Both directions, start source | 7,926,232 | 21,821,203 | 6,776 | 2,091 | 0 / 0 |
| Both directions, both sources | 9,034,609 | 22,929,580 | 6,776 | 2,091 | 0 / 0 |

For each ordered pair enumerate simple two- and three-hop compiler
routes. Count a hop as located if its caller file and at least one of
its physical call lines occur in a source range, reference site or
hypothesis. Require all hops of the **same** route. Multiple expressions
can share a line. Neutral references and hypotheses are still weak.
These numbers measure whether a reader could find a place to look.
They cannot certify a binding, a new verified path or task accuracy.
The client still reports 4,773 verified paths in every fixed-orient arm.

## Why keep both directions

The directed arm keeps the start source and outward groups plus the
destination's incoming groups. On 56 tasks it lost at least one useful
line. In 54 cases that coordinate appeared among the start's hypotheses,
in two among incoming references. The aggregate increase hid 43 lost
routes. This diagnosis informed the next variants on the same corpus.

The remaining projections keep the two handles, names, locations,
signatures, every returned caller, callee, neutral reference and
hypothesis with its stored labels, plus available directional totals.
They omit structural context such as siblings, class peers, parents and
children. They report the narrower scope and non-exhaustive coverage.
The conservative variant also keeps both original bounded source
windows, including continuation tokens. Every one of the 6,849 original
fallback replies was smaller, by at least 141 tokens. This held in all
15 projects with misses. It is an offline transformation of a complete
response and does not establish a CPU saving.

A hint adds up to three lines around a weak site only if the start
window does not already show the site. Of 550 eligible leads, 311 added
text. The original indexed file hashes, spelling and coordinates must
agree. The 119 new sets of lines cost only 23,591 extra tokens, but
[negative controls](CONTROLS59.md) expose a real risk of suggesting the
wrong target. Keep hints separate from the no-hint experiment.

## Interaction with orientation

Reprice the fallback on the actual misses for each orientation arm.
The compact first request assumes correct endpoint names. Even the
file retry uses a known file, and the scorer knows the right handle
when choosing among results. The two-file arm assumes both paths up front.

| Orientation | Fallback | Misses | Calls | Verified paths | All tokens | Change vs original |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Original | Full | 6,849 | 34,966 | 4,773 | 28,003,835 | — |
| Names then file | Full | 7,442 | 34,592 | 4,812 | 25,359,213 | −9.44% |
| Names then file | Both sources | 7,442 | 34,592 | 4,812 | 19,818,328 | −29.23% |
| Names then file | Start source | 7,442 | 34,592 | 4,812 | 18,623,661 | −33.50% |
| Both files known | Both sources | 7,412 | 32,662 | 4,812 | 15,767,959 | −43.69% |
| Both files known | Start source | 7,412 | 32,662 | 4,812 | 14,576,341 | −47.95% |

The start-only variant saves another 1,108,377 tokens on the original
fallback cohort. Another ordinary inspection at the original mean cost
on about 7.9% of those misses would erase this incremental gain. This
is a sensitivity calculation. Actual follow-up costs remain open.

## Small independent reading check

Two isolated Terra 6.1 xHigh reviewers each saw twelve private evidence
packets with start and goal names. Each task had one full response and
one start-source response with optional hint, assigned to opposite
reviewers. They did not receive labels, condition names or compiler
answers. The visible fields differ. Six tasks were eligible for hints,
so this deliberately overrepresents that case.

Both formats yielded a correct first call line on 12/12 tasks. Reviewers
wanted additional source on 12/12 full and 11/12 projected responses.
Only the projected arm produced a whole-path proof claim, on Cobra's
`ExecuteC` to `CheckErr`. The chosen line 1166 is correct, but the
`UsageString` evidence at that location was presented as an unverified
site. The full path was not established under the indexed call policy.
No follow-up reads were issued. This small line-selection diagnostic
cannot establish end-to-end accuracy, the effect of hints, or behavior
on the recommended no-hint projection. A full blind agent trial is pending.

## Reproduce

Use the [cycle 56 traces](MISSES56.md#reproduce) and generate matching
[cycle 58 orientation rows](ORIENT58.md#reproduce) in the same project
order. Use the dev environment with installed grammars, `PYTHONHASHSEED=0`
and `tiktoken==0.14.0`. Keep captures private under `.ai/` because
they include source. Run once per project using its associated compiler
sites, for example

```sh
python -m research.navigation.capture59 csharp "$root" "$sites" .ai/trace .ai/orient > .ai/fixture
python -m research.navigation.fallback59 .ai/fixture > .ai/scores
```

Join scores to orientation records by project and ordered pair. For
each `not-found` in the relevant arm subtract `full.tokens` and add
the variant cost. A missing `site` uses `full`. All other requests
keep their original costs. The no-hint arms are `plain` (start) and
`both_plain` (both). For the reading check, use one Python Random(59)
to shuffle original misses in C#, Rust, Go order. Within each language
take two distinct starts with hints then two without, skipping already
selected starts. Shuffle the twelve tasks. Each reviewer gets one of
each pair of tasks in each format, reversing assignment for the other
reviewer. Grade the first line against any first-hop witness.
