# Cycle 65 · When agents choose to inspect

Offer compact endpoint evidence on request in the next integration trial.
Leave the default path miss small. Keep qualified orientation separate.
Both experiments passed all location and behavior checks on their six
paired questions. These are small, purposefully selected tasks.

## Choice after a miss

Start with the same bounded miss, endpoint names and handles. The
[standard arm](trial65.py) offers full inspection, ordinary follow-ups or
stopping. Choice also offers the [cycle 64 compact fallback](TRIAL64.md)
with a candidate line when available. It keeps both endpoint windows.
No agent was required to retrieve a fallback.

| Arm | Requests | Replies | Answers | Visible tokens | Calls | Manual reads | Correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Standard | 161 | 15,935 | 405 | 16,501 | 16 | 3 | 6/6 |
| Choice | 136 | 10,025 | 392 | 10,553 | 16 | 4 | 6/6 |

| Task | Standard | Choice | First action after the miss |
| --- | ---: | ---: | --- |
| FastMember counter | 4,707 | 1,885 | Full / compact |
| Chi search limits | 212 | 211 | Both stopped |
| Dapper type-array overload | 6,097 | 2,746 | Full / compact |
| MediatR post-processors | 3,168 | 3,431 | Full / compact |
| Scriban search scope | 206 | 208 | Both stopped |
| Dapper table parameter | 2,111 | 2,072 | Full / compact |

The choice arm used **36.05% fewer visible tokens**. Both arms cited
FastMember line 64. In the new Dapper overload task the hint pointed to
line 1641. The solver read lines 1681–1728 and cited the correct call at
1710. A correct answer can coexist with a misleading suggestion. The
revised filter below was developed separately and was absent from the trial.

Full inspection on all six tasks would cost 11,930 reply tokens. Standard
actually retrieved 8,583 (71.94%). Choice replaced all four full requests
with 5,557 compact tokens (−35.26% on that component), with zero requests
to restore the full view. The remaining difference comes from follow-ups
and answers. FastMember and the overloaded Dapper task account for more
than the net savings.

Using the [cycle 64 automatic projection](TRIAL64.md#should-every-miss-return-evidence)
on these same six replies adds 7,914 tokens to the bare misses. That is
below 8,583 for full on demand but above 5,557 for compact on demand.
Of the automatic cost, 2,347 tokens fall on the two search audits.
This is a fixed-action comparison. Automatic inclusion would also avoid
four requests. The two audit questions intentionally allow stopping.
The trial cannot estimate their frequency in ordinary work.

## Audit of candidate lines

The [replay](../navigation/hints65.py) classifies each proposed line
using the visible endpoints and the indexed owner before checking any
compiler route. Of the original 103 lines outside recorded routes, 97
came from Scriban, five from memchr and one from Dapper. The rows below
are mutually exclusive, in priority order.

| First applicable rule | On a known route | Outside |
| --- | ---: | ---: |
| Competing callers or multiple matching names | 70 | 48 |
| An outgoing handle contradicts the proposed owner | 15 | 10 |
| Direct match already represented by a caller site | 676 | 24 |
| Destination has a shorter lead inside the owner | 27 | 2 |
| Only a bare name supports the intermediate owner | 65 | 19 |
| Supported line already visible | 1 | 0 |
| New line with matching handle or qualified suffix | 110 | 0 |
| Total | 964 | 103 |

For example, the two Dapper MultiMapImpl overloads both reach
GenerateDeserializers. A shared name cannot resolve which overload
the start invokes. On Scriban, a proposed SetArgumentValue at 1672
was outside the recorded route. The endpoint already listed a possible
direct call to FillRemainingOptionalArguments at 1548 inside CallAsync.
Suppressing that detour removed the last outside line after the initial
qualification experiment. This rule was informed by the evaluation data.

The strict policy would retain FastMember's ambiguous line 64. It would
retain only **110 of 191** previously hidden on-route coordinates (57.59%).
The direct rows still have their original one-hop evidence. Treat matching
a physical line as a navigation lead. It cannot certify a binding.

On the additional 593 misses from the exact-name client, 108 of 161
original proposals were on a known route. The strict policy retained two,
both on-route. This is too little independent coverage to claim reliability.
These extra questions share projects with the original set. The test
suite also covers a changed source hash, matching and conflicting owners,
multiple candidates and an existing shorter lead.

## Qualified orientation on new projects

[Six cases](lookup65.py) compare compact orientation against the same
compact representation with qualified names on same-file collisions.
All initial pages contained both target handles. The tasks use four
Rust crates and two Go modules outside the cycle 64 agent trials.

| Arm | Requests | Replies | Answers | Visible tokens | Calls | Both targets in first inspect | Extra first selections | Correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact | 274 | 16,289 | 335 | 16,898 | 13 | 5/6 | 2 | 6/6 |
| Qualified | 250 | 15,133 | 356 | 15,739 | 13 | 6/6 | 0 | 6/6 |

| Input | Compact | Qualified |
| --- | ---: | ---: |
| serde_json 1.0.154 | 2,345 | 2,610 |
| yaml.v3 v3.0.1 | 3,111 | 3,150 |
| url 2.5.9 | 4,083 | 3,086 |
| uuid v1.6.0 | 1,673 | 1,694 |
| axum 0.8.9 | 2,616 | 2,718 |
| tracing-core 0.1.36 | 3,070 | 2,481 |

Initial evidence grew 7.74% (4,588 → 4,943). Visible cost fell **6.86%**
overall, with savings on two of six questions. The url solver avoided a
second inspection. The qualified serde_json solver added a manual read.
Charging the actual instruction strings on each task changes the totals
to 23,270 and 22,183 (−4.67%). First-choice accuracy and complete answers
were scored separately. Compare against ordinary orientation on broader
workloads before changing the wire contract.

### Packing inside the search budget

In a temporary copy of orient_workspace at `d1652bd`, keep the ordinary
enforce_budget result as raw. If two or more candidates survive, call
the [compact projection](trial63.py) on raw. When it saves space, build
a handle-to-qualified-name mapping from the surviving state.matches and
state.weak symbols, skipping missing names. Run [annotate](../navigation/replay63.py)
with the original character count as its ceiling. No second index read.

Across 6,135 [name probes and 45 controls](../navigation/ORIENT62.md),
4,060 pages changed. All 6,180 matched the separate-read gateway byte
for byte. Removing annotations, unpacking rows and restoring the original
estimate reproduced every original page, including ordering, coverage
and file-only matches. All final pages stayed within 3,200 characters.

| Paired pass | Normal CPU, s | Compact with qualification CPU, s |
| --- | ---: | ---: |
| 1 | 12.434 | 12.770 |
| 2 | 16.319 | 16.909 |
| 3 | 17.333 | 17.945 |

Median paired CPU rose 3.53%. Alternate first implementation per request,
reverse the starting arm per pass, and time the full core orientation call.
Compare the separate-read gateway on pass one outside the timer.

## Reproduce

Follow the [Codex protocol](CODEX_AB.md) with Python 3.14 and tiktoken
0.14.0. Run the trial62 through trial65 and orient62 unit tests first.
Use the [cycle 59 inputs](../engine/INSPECT59.md#reproduce) for path
tasks. For lookups index the six versions above from fresh roots. Use
the project keys in TASKS and separate JSON maps of absolute roots.
Point SYNAPSE_DATA_DIR to the corresponding indexes.

```sh
python -m research.benchmarks.trial65 .ai/path prepare .ai/roots.json "$captures/cs" "$captures/go"
python -m research.navigation.hints65 "$requests" "$captures"
python -m research.benchmarks.lookup65 .ai/lookups prepare .ai/lookuproots.json
```

Four fresh GPT-6.2 Sol High agents solved sessions a and b in each family.
Assignment alternated by task. Use one show, up to six follow-ups and
one answer. Allow the same follow-ups as cycle 64, plus the options
listed on the miss. Require one ordered route for flow questions and
empty sites for search audits. Check the two requested expression lines
on lookups. Run blind and grade the two shuffled sets with GPT-6.1
Terra xhigh against the [key](TRIAL65_KEY.md), then run join.

All 58 evidence calls replayed identically with no request errors.
Visible tokens count canonical actions, gateway responses including
question wrappers, and submitted answers in o200k_base. The first path
reply includes the miss. Exclude instructions unless specified, shell
framing, private reasoning and scoring. Total model usage was unavailable.
