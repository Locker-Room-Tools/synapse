# Cycle 67 · Choosing inspection and packing orientation

Based on `2037fab`. Enable packed orientation for MCP and keep object
rows as the default in core. Clarify that compact inspection requires
exactly two endpoints. Keep structural context available through ordinary
inspection. No automatic fallback or speculative call line was added.

## Voluntary inspection

[Six questions](trial67.py) start with a bounded path miss and two endpoint
handles. Four ask for routes. Two require another declaration from the
same class. Solvers saw the real inspect schema and submitted JSON
arguments. There was no separate list of suggested modes.

| Block | Arm | Requests | Replies | Answers | Visible total | Calls | Request errors | Correct |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Availability | Standard | 504 | 20,559 | 531 | 21,594 | 18 | 0 | 6/6 |
| Availability | Choice | 578 | 21,901 | 552 | 23,031 | 20 | 1 | 6/6 |
| Guidance | Choice | 635 | 17,814 | 564 | 19,013 | 21 | 1 | 6/6 |
| Guidance | Guided | 566 | 17,052 | 586 | 18,204 | 20 | 0 | 6/6 |

Simply offering compact cost **6.65% more** in the first block. The agent
chose ordinary inspection for all four routes. On ToZonedClock the
single-symbol compact request was rejected and retried with default.
Most extra tokens came from ToLocalDateTime, where a batch inspection
replaced a short manual read. The compact error alone cannot explain
the increase.

After diagnosing the error we changed just the mode guidance. The
second block used two fresh solvers. Both arms selected compact for all
four routes. The old wording again elicited a one-symbol compact request
on ToZonedClock. Explicit guidance avoided this and kept both structural
tasks in ordinary mode. Visible cost fell **4.25%**. The ToLocalDateTime
task alone saved 845 tokens, more than the overall difference of 809.
No valid compact inspection required a full retry. The old wording
produced very different choices across blocks. Do not infer a stable
adoption rate or compare the new wording to the first block's standard
arm. The displayed schemas separately cost 460, 487 and 482 o200k_base
tokens for standard, choice and guided.

## Fresh orientation tasks

[Six projects](lookup67.py) test three pages with same-file duplicates
and three without. Compare the default object format with the packed
and qualified gateway from cycle 66. Both solvers selected exactly the
two target handles first in all cases. Both answered all questions
correctly, including physical expression lines.

| Project | Repeated names in one file | Default | Packed |
| --- | --- | ---: | ---: |
| Click 8.4.1 | Yes | 3,048 | 3,009 |
| python-dotenv 1.2.2 | No | 3,629 | 3,366 |
| HTTPX 0.28.1 | Yes | 3,776 | 3,606 |
| jsonschema 4.26.0 | No | 3,207 | 3,055 |
| httpcore 1.0.9 | Yes | 3,572 | 3,337 |
| http 1.5.0 | No | 3,119 | 2,973 |

| Arm | First replies | Requests | All replies | Answers | Visible total | Calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Default | 5,925 | 268 | 19,698 | 385 | 20,351 | 13 |
| Packed | 4,822 | 279 | 18,685 | 382 | 19,346 | 14 |

First replies fell **18.62%**. All six tasks saved tokens after follow-ups,
**4.94%** overall. The extra call reread part of TypeChecker.is_type
in jsonschema. Both arms had inspected the same handles and received
lines 94–120, including the requested lookup at 116. No source was lost.
Counting gateway instructions on every question gives 26,609 → 25,814
(−2.99%). The integrated MCP tool descriptions are shorter than the
prototype. The serialized default schema measured 732 → 717 o200k_base
tokens using the schema budget test on Python 3.14. The final MCP
orientation matched all six candidate pages. The solver instructions
were those of the gateway, so measure adoption with the final handshake
separately.

## Engine replay

The core reuses the rows that survive budget enforcement and names in
the same search snapshot. It skips reparsing the original payload and
performs no extra SQL. When repeated names occur, try the qualified
form first. If that would expand the original reply, retry without q.
Packing still serializes the projected reply to estimate its cost and
verify the final length. A minimal hard-cap response stays unchanged.

| Page | Probes | Default tokens | Packed tokens | Median paired CPU change |
| --- | ---: | ---: | ---: | ---: |
| Under two rows | 2,120 | 302,949 | 302,949 | +0.06% |
| No same-file collision | 1,460 | 652,915 | 552,107 | +1.51% |
| Same-file collision | 2,600 | 1,974,779 | 1,652,201 | +2.02% |
| All | 6,180 | 2,930,643 | 2,507,257 | **+1.33%** |

**14.45% fewer reply tokens**. All 4,060 packed pages fit the original
length. All 6,180 matched the reference gateway byte for byte and
reconstructed their original JSON after undoing the projection. Three
paired CPU totals in seconds were 11.457 → 11.605, 11.170 → 11.318
and 11.383 → 11.543. The [cycle 65 prototype](TRIAL65.md#packing-inside-the-search-budget)
added 3.53% on the same probes in a separate run.

## Reproduce

Use the [Codex protocol](CODEX_AB.md) and [key](TRIAL67_KEY.md) with
Python 3.14.4, tiktoken 0.14.0 and Codex CLI 0.177.4. Run the trial62
through trial67 and orient62 tests before launching solvers. Use the
[cycle 66 source roots and compiler fixtures](TRIAL66.md#reproduce).
Run trial67 once per block with output directory names path and guided.
Use the same CLI as cycle 66 except that inspect takes one JSON argument.
Questions requesting declarations replace route scoring with the two
explicit physical locations. Each block alternates arms across tasks.

Copy each installed Python package directory without bytecode to a
separate root named for its module. Use the unpacked http crate root.
Index each with bootstrap disabled. Supply absolute paths by project key.
For the lookup gateway use the baseline src directory first on PYTHONPATH
to retain the original server and tool instructions. Use the working
tree for the trial67 inspection schema.

```sh
python -m research.benchmarks.trial67 .ai/path prepare .ai/holdroots .ai/*.fixtures
python -m research.benchmarks.trial67 .ai/guided prepare .ai/holdroots .ai/*.fixtures
python -m research.benchmarks.lookup67 .ai/lookups prepare .ai/roots.json
```

Six fresh GPT-6.2 Sol High agents solved sessions a and b. Three separate
GPT-6.1 Terra xhigh judges scored shuffled answers before joining labels.
All 106 evidence requests replayed identically, including two rejected
single-symbol requests. Count canonical actions, gateway responses and
submitted answers. Exclude instructions unless specified, shell framing,
private reasoning and scoring. Total billed input was unavailable.

For CPU use the [cycle 65 probes](TRIAL65.md#packing-inside-the-search-budget)
and alternate OrientRequest.packed on and off per request, reversing
the first arm per pass. Time only orient_workspace using process_time_ns.
Outside timing compare against lookup64.qualify on trial63.project, then
use replay62.unpack, remove q and restore the old estimate. Check exact
serialized equality. Classify by duplicate pairs of file and name across
matches and weak rows. Report median relative changes across three passes.
