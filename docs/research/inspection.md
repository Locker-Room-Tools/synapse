# Caller visibility and response cost

The [replay](../../research/inspect_replay.py) compares two versions of inspection on
the same index of Synapse `b6ee279`. Its target set consists of all 226 declarations in
`src/` with indexed invocation edges from named callers in both `src/` and `tests/`.
This includes heuristic edges. Presence of an edge does not establish a runtime call.

## Two-call evidence

The first call orients on exact declaration names. The second inspects the target
handles. A batch passes only if every target was a primary match, every requested
symbol was returned, and each showed both kinds of callers. The evaluator knows the
target handles, so this measures evidence availability under ideal selection.
Triples use consecutive file, line and stable-ID order, skipping the final singleton.

| Batch | All targets in primary matches | Both categories before | Both categories after | Source lines before and after |
| --- | ---: | ---: | ---: | ---: |
| Single | 226/226 | 219/226 | 226/226 | 3,516 |
| Triple | 75/75 | 65/75 | 75/75 | 2,360 |

Eleven symbols lacked a visible production caller across ten batches of three.
For example, the first twelve callers of `orient_workspace` were tests. The new
last slot includes the call at `mcp/tools.py:171`. A test caller leaves the list.
The same trade applies in reverse when production paths fill the list. The code only
substitutes at a cut, keeps the first caller and neutral groups in place, and
requires equal resolution and confidence. Path classification is heuristic.

## Fixed transcript pilot

Two fresh GPT-6.1 Terra sessions at xhigh effort read four pairs of frozen tool outputs
each. They saw opposite versions per task, alternating assignment across tasks.
A separate Terra judge scored anonymized answer summaries against nine facts.
Each question required identifying a production path and a relevant test. The
global skill question also asked for the shared installer. Exact request and
delegation locations together earned one production point on each MCP question.

| Prompt focus | Inspected symbols | Baseline | Mixed callers |
| --- | --- | ---: | ---: |
| Orientation entry and budget test | `orient_workspace`, `OrientRequest` | 1/2 | 2/2 |
| Parser stage and missing query test | `load_query`, `extract_references` | 1/2 | 2/2 |
| Inspection entry and budget test | `inspect_symbols`, `InspectRequest` | 1/2 | 2/2 |
| Global skill path, installer and preservation test | `resolve_global_skill_path`, `install_skill` | 2/3 | 3/3 |

All four previously missing facts were production callers. Each arm used eight
tool outputs. Their combined `o200k_base` counts were 17,504 and 17,490 tokens.
These tasks deliberately concentrate on diagnosed misses. Agent-selected queries,
follow-up requests, total model usage and performance on unseen repositories were
not measured. This small pilot supports the tie rule for those cases. It cannot
predict the average benefit or the cost of displacing a particular test caller.

## Token accounting and packing

Token counts below cover only the inspection JSON. The existing hard bound is
9,600 characters. The four-character estimate is independent of tokenizer choice.

| Baseline | Median estimate | Median o200k tokens | Above 2,400 | Total tokens | Packed total | Reduction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single | 970.5 | 1,342.5 | 5/226 | 326,857 | 299,875 | 8.3% |
| Triple | 2,377 | 3,303 | 75/75 | 241,418 | 215,574 | 10.7% |

The experiment moves the five repeated field names into one `site_fields` array
and replaces complete sites with positional rows. Missing or extra fields leave
the entire response unchanged. Every packed response is decoded and checked for
structural equality. The original budget metadata is kept for the comparison.
With caller balancing enabled, the uncompressed totals were 326,869 and 241,391.

A separate reader recovered the nine pilot facts from the packed candidate outputs
(15,896 tokens including orientation). This initial test used complete sites only.
See [the production comparison](#production-site-rows) for the format now in use.

## Reproduce the original caller comparison

[Prepare the fixed snapshot](../../research/README.md) first. The optional dependency
and tokenizer vocabulary may require an initial download. They are outside indexing.

```sh
mkdir -p .ai/mixed-callers
git archive a36deec src research/inspect_replay.py | tar -xf - -C .ai/mixed-callers
for source in .ai/corpus/src .ai/mixed-callers/src
do
  PYTHONPATH="$source" uv run --frozen --extra dev --with tiktoken python .ai/mixed-callers/research/inspect_replay.py .ai/corpus
done
```

## Packing on two larger repositories

Using the [pinned archives and reference indexes](large-lookup.md), we repeated
the comparison on 120 declarations per repository. We selected symbols with
`kind IN ('method','function','class')` and `file_path LIKE 'src/vs/%.ts'` for
VS Code or `file_path LIKE 'Lib/%.py'` for CPython, ordered by stable ID. A fresh
`random.Random(42).sample(handles, 120)` per repository chose the handles.
The sample includes tests. We inspected them individually and in consecutive
triples, then ran `measure` with `o200k_base` on the serialized responses.
The reference code used the endpoint and file lookup optimization described
in [the large repository report](large-lookup.md#batch-inspection).

| Corpus | Batch size | Requests | Original tokens | Packed tokens | Reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| VS Code | 1 | 120 | 136,940 | 132,530 | 3.2% |
| VS Code | 3 | 40 | 114,549 | 109,397 | 4.5% |
| CPython | 1 | 120 | 132,465 | 127,497 | 3.8% |
| CPython | 3 | 40 | 112,572 | 106,834 | 5.1% |

All 320 responses round-tripped. The smaller savings here depend on the
sampling method. The Synapse baseline deliberately focused on declarations
with known callers in both source and tests. The larger samples did not
require any callers. These are offline estimates with identical evidence.

## Production site rows

The [new contract](../tools.md#reading-site-rows) applies to all four relation
groups and unresolved hypotheses. A missing value occupies a null slot. Packing
runs before budget enforcement, so inspection can retain evidence that older
responses dropped. A single short site can cost more because of the header.

We compared `4c82036` with the row renderer using the same index of the
174-file Synapse snapshot. This index includes the newer Python import
resolver, giving 232 eligible targets. The last singleton is excluded from
triples. Each arm ran 232 single-symbol and 77 three-symbol inspections under
the same 9,600-character limit. The replay checks both encoding directions.

| Evidence or cost | Single, objects | Single, rows | Triple, objects | Triple, rows |
| --- | ---: | ---: | ---: | ---: |
| Inspection tokens, o200k_base | 332,880 | 305,189 | 248,429 | 238,464 |
| Relation sites | 2,911 | 2,911 | 2,690 | 2,834 |
| Unresolved hypotheses | 42 | 42 | 14 | 23 |
| Source lines | 3,551 | 3,551 | 2,365 | 2,829 |
| Batches with both caller categories for every target in two calls | 232 | 232 | 76 | 77 |

Singles used 8.3% fewer tokens. Triples used 4.0% fewer while retaining
144 additional relation sites and 464 additional source lines in aggregate.
This compares actual inspection output, including budget metadata. Counts
exclude prompts, tool descriptions, orientation and model answers.

### Reading check

Two Terra 6.1 readers received four fixed orientation/inspection transcript
pairs each, with opposite format assignments alternating by task. Neither
reader saw the arm labels or the other answers. We checked their answers
against the stored caller, target, file, use line, resolution, confidence and
usage kind for the orientation wrapper and its minimum-budget test, the query
loader and missing-file test, the inspection wrapper and public-cap test, and
the global uninstall and two installation wrappers. Both formats yielded all
11 requested sites correctly. Across the four tasks the eight tool outputs per
format used 17,477 tokens with objects and 16,863 with rows. This checks reading
of fixed evidence. It does not measure autonomous tool choices or other models.

### Reproduce the renderer comparison

Use the current development environment and the same archived `.ai/corpus`
as above. Index it once in a new data directory using the pre-change renderer.
The offline tokenizer needs a cached vocabulary.

```sh
mkdir -p .ai/site-baseline
git archive 4c82036 src | tar -xf - -C .ai/site-baseline
export SYNAPSE_DATA_DIR="$PWD/.ai/site-replay-data"
PYTHONPATH=.ai/site-baseline/src .venv/bin/python -m synapse index .ai/corpus
for source in .ai/site-baseline/src src
do
  PYTHONPATH="$source" uv run --offline --frozen --extra dev --with tiktoken python research/inspect_replay.py .ai/corpus
done
```
