# Cycle 64 · A call line after a miss and an owner before inspection

Keep both navigation changes in research. A marked compact inspection
saved **41.88%** on three tasks that needed endpoint evidence. Whether to
attach that evidence to every path miss is a separate cost decision.
Qualified names saved **24.19%** on four ambiguous lookups, with one
behavioral omission under the frozen rubric.

## After a path miss

Three fresh GPT-6.2 Sol High agents each solved the same three C# tasks
once. Rotate arms across tasks so each solver sees each format once.
Start after a confirmed path miss. Use the same orientation, ordinary
inspection and manual read commands for follow-ups. The compact arms
keep both source windows and one-hop evidence. A full endpoint inspection
is always available on request. The marked arm adds one source line
with its absolute number and a name-only warning. The file hash must
match. The hint preserves the site's resolution, confidence and usage.

| Arm | Requests | Replies | Answers | Visible tokens | Calls | Manual reads | Correct routes | Correct facts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 151 | 12,385 | 228 | 12,764 | 9 | 0 | 3/3 | 3/3 |
| Compact | 110 | 7,233 | 230 | 7,573 | 9 | 3 | 2/3 | 3/3 |
| Marked compact | 100 | 7,086 | 233 | 7,419 | 8 | 3 | 3/3 | 3/3 |

| Task | Full | Compact | Marked | Candidate line |
| --- | ---: | ---: | ---: | --- |
| FastMember | 6,199 | 2,471 | 2,209 | TypeAccessor.cs 64, ambiguous |
| Dapper | 2,524 | 1,874 | 1,923 | SqlDataRecordListTVPParameter.cs 42, exact |
| MediatR | 4,041 | 3,228 | 3,287 | ServiceRegistrar.cs 346, scoped |

The unmarked compact arm repeated the [cycle 61 slip](TRIAL61.md#interactive-diagnostic)
at blank line 63. Both other arms cited CreateNew on 64. No answer
selected a wrong target or invented a different route. The marked arm
still read TypeAccessor.cs twice. No compact solver requested full
recovery. The first call was visible in the start window on each task.
The Dapper and MediatR intermediate sites had line pointers. FastMember's
middle line was absent from both windows and all returned pointers.

FastMember contributed 3,990 of 5,345 tokens saved against full. The
other two together saved 20.64%. Adding the mark to compact changed
7,573 to 7,419 tokens, including different follow-ups. One observation
per arm cannot establish a causal accuracy gain. These tasks were chosen
to exercise the hint, so the results do not estimate how often it applies.

## Should every miss return evidence?

The [offline replay](../navigation/misses64.py) used 6,849 original
Go, Rust and C# misses. The candidate compares the names of outgoing
calls with up to three callers of the destination. For a possible
intermediate call, check up to twelve unresolved sites by name for a
single matching owner in the sample. This bounded match can be wrong.
Read at most one line of up to 240 characters. A changed file, empty
line or oversized projection yields no annotation. The [stale-source
test](test_trial64.py) changes the call after hashing.

- Of 1,067 proposed lines, 964 occurred on at least one compiler route
  and 103 did not. Among 227 lines absent from the existing windows
  and pointers, 191 were on a known route and 36 were outside them.
  The manifests cover a bounded set of routes. A coordinate match
  cannot establish a unique target, and an unmatched line can still
  contain a real call unrelated to the requested route.
- Bare miss replies cost 548,615 tokens. Ordinary endpoint inspection
  after every miss adds 14,108,864. Marked compact evidence alone
  cost 9,089,148, down 35.58% on that component.
- Keeping the miss and its coverage, nesting fallback evidence, marking
  the page incomplete and recalculating the estimate cost 9,655,602
  tokens. All pages fit 9,600 characters. This saved 34.13% against
  always requesting full inspection and cost 17.6 times the bare miss.
- Automatic evidence must displace more than 9,106,987 reply tokens
  to break even. That is **64.55% of full inspection token volume**,
  equivalent to that fraction of misses only at equal mean cost.
  Additional recovery reads raise the threshold. Actual client demand
  is unknown. Test explicit opt-in before changing the default.

## Choosing an implementation

Two different fresh GPT-6.2 Sol High agents solved four cross-file tasks.
Swap assignment after each task. Compare shared rows with and without
[qualified names](TRIAL63.md#spend-the-space-on-disambiguation). Both
arms saw the two desired handles in the first orientation on every task.

| Arm | Requests | Replies | Answers | Visible tokens | Calls | Both targets in first inspect | Extra first selections | Locations | Facts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact | 330 | 16,351 | 279 | 16,960 | 11 | 3/4 | 5 | 4/4 | 4/4 |
| Qualified | 215 | 12,353 | 290 | 12,858 | 9 | 4/4 | 2 | 4/4 | 3/4 |

| Task | Compact | Qualified |
| --- | ---: | ---: |
| ascii byte slice | 5,923 | 3,208 |
| Chi HTTP writer | 3,533 | 3,578 |
| base64 String | 2,838 | 2,389 |
| bytes Chain | 4,666 | 3,683 |

The first evidence grew from 3,162 to 3,456 tokens. On the repeated
ascii case the qualified arm chose the byte slice immediately. On Chi
it cited the right delegation line and described basicWriter.flush
forwarding to the original writer, but omitted the explicit delegation
from httpFancyWriter.Flush to its embedded basicWriter. Keep the blind
failure. The difference in answer quality is inconclusive.

The lookup gateway printed real server and tool instructions. Charging
1,062 tokens per task and another 12 for the qualified decoder changes
the totals to 21,208 and 17,154 (−19.12%).

### Cost of retrieving names

On the [6,135 frozen probes](../navigation/ORIENT62.md#cpu-and-reproduction),
record the qualified name already present on each candidate as
`_candidate_entry` emits its handle. Clear the mapping on every query.
Pass it to annotate for changed pages. Compare with the [gateway](lookup64.py)
opening another read session and resolving visible handles. Both produced
identical bytes across all queries, with 1,208 annotated pages.

One instrumented Python 3.14 pass used 21.416 CPU seconds for orientation
including capture, 0.422 for packing and 0.195 for annotation from captured
names. Reopening the index and annotating took 3.517 seconds. Use the
existing candidate when testing integration. This diagnostic includes
instrumentation and a shared host. It cannot establish production latency.

## Reproduce

Use the [Codex protocol](CODEX_AB.md), Python 3.14 and tiktoken 0.14.0.
Run test_trial62.py through test_trial64.py before collecting answers.
For paths use the [cycle 59 indexes and requests](../engine/INSPECT59.md#reproduce)
and the original capture directory containing cs, rust and go. For
lookups index ascii 1.1.0, base64 0.22.1, bytes 1.12.2 and [Chi](../engine/GRAPH48.md#reproduce).
Provide JSON maps from project names in TASKS to absolute roots. Set
SYNAPSE_DATA_DIR to the corresponding indexes before each experiment.

```sh
python -m research.benchmarks.trial64 .ai/path prepare .ai/roots.json "$captures/cs"
python -m research.navigation.misses64 "$requests" "$captures"
python -m research.benchmarks.lookup64 .ai/lookups prepare .ai/lookuproots.json
```

Use a/b/c on [path tasks](trial64.py) 1–3 and a/b on [lookups](lookup64.py)
1–4. One show, at most six follow-ups and one answer. Permit inspect
with one to three handles or a handle and line, read up to 60 lines,
orient up to eight terms and full on path tasks. Ask for ordered
expression locations and a short behavior answer. Score any one
complete compiler route on paths and the two requested sites on lookups.

Run blind, grade each shuffled set separately using the [key](TRIAL64_KEY.md)
and an independent GPT-6.1 Terra xhigh judge, then run join. All 46
evidence requests replayed identically with no errors. Visible exchange
uses o200k_base on canonical actions, gateway replies with question
wrappers and submitted answers. Original path attempts, instructions,
shell framing, private reasoning and scoring are excluded. Total model
usage was unavailable.
