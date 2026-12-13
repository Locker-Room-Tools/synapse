# Cycle 63 · Six cross-file flows

Keep the current MCP format. Compact orientation reduced the first evidence
by 19.69% and cost 11.71% more across the sampled exchanges. Inspect-only
line numbers cost 3.23% more. All four arms answered all six tasks correctly.

## Paired results

Four fresh GPT-6.2 Sol High agents each solved six tasks in order. Within
each pair the arms swapped on each task. A separate GPT-6.1 Terra xhigh
judge scored shuffled behavioral answers using the [frozen key](TRIAL63_KEY.md).
The [gateway](trial63.py) independently checked both expression locations
in order and replayed all 44 evidence requests. No errors or manual reads
occurred. The sample covers five projects outside the cycle 60–62 agent
trials. Gin contributes two tasks. One pair per question cannot estimate
how often an agent will choose the same follow-up.

| Arm | Requests | Replies | Answers | Visible tokens | Calls | Joint |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Normal orientation | 339 | 17,880 | 418 | 18,637 | 14 | 6/6 |
| Shared fields | 394 | 20,015 | 410 | 20,819 | 16 | 6/6 |
| Plain inspection | 59 | 11,129 | 428 | 11,616 | 7 | 6/6 |
| Numbered inspection | 59 | 11,516 | 416 | 11,991 | 7 | 6/6 |

Visible tokens follow [cycle 62](TRIAL62.md#paired-agent-results). Count
canonical actions, replies including question wrappers and submitted
answers with o200k_base. Each show also printed the actual MCP instructions
and tool descriptions. Charging these separately per task adds 1,039 tokens
for normal or either inspection arm and 1,062 for compact, including the
decoder sentence. With that charge the orientation comparison becomes
24,871 → 27,191 (+9.33%). This excludes framework overhead, other prompts,
private reasoning and judge traffic. Total model usage was unavailable.

| Task | Normal | Shared fields | Plain | Numbered |
| --- | ---: | ---: | ---: | ---: |
| Gin route insertion | 3,174 | 2,914 | 2,020 | 2,076 |
| httpdate parsing | 2,277 | 2,252 | 1,941 | 1,980 |
| Prometheus labels | 3,857 | 2,916 | 2,702 | 2,829 |
| ASCII validation | 5,365 | 8,973 | 2,151 | 2,233 |
| pflag string access | 2,498 | 2,350 | 1,728 | 1,769 |
| Gin path joining | 1,466 | 1,414 | 1,074 | 1,104 |

### Why a smaller page cost more

On ASCII validation, both agents initially inspected other implementations
of `as_ascii_str`. The normal arm reached the byte slice on its second
inspection. The compact arm repeated orientation with new terms, inspected
the ASCII character slice and then the byte slice. That task cost 3,608
extra tokens, outweighing the 1,426 saved on the other five. Neither
representation identified the implementing type. The traces establish the
cost of this detour. Its cause could include sampling variation.

Holding the normal requests fixed, swapping only the six orientation
pages saves 962 reply tokens (17,880 → 16,918). On the actual Prometheus
task the normal arm also inspected the hash helper alongside the constraint
helper, so the interactive difference includes a change in evidence sought.

For the other pair we supplied the same two handles up front. Preparation
verified that each decisive line was in the corresponding source window.
Only inspection text gained line numbers. Both arms made one extra
inspection on Prometheus. Accuracy was already at ceiling.

### Spend the space on disambiguation

An offline [replay](../navigation/replay63.py) labels same-file, same-name
candidates with the stored qualified name when available and distinct.
Append a column `q` only if all annotations together fit the original
character count. Check ranked and weak rows together. The ASCII page now
shows `<[u8] as AsAsciiStr>::as_ascii_str`. Across the six initial pages
the original, compact and annotated forms cost 4,886, 3,924 and 4,089
tokens. The annotated form saves 16.31%. No solver saw this variant.

| Frozen probes | Queries | With labels | Original | Compact | With qualified names |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whole, prefix and case | 6,135 | 1,208 | 2,903,916 | 2,412,140 | 2,484,634 |
| File only | 15 | 0 | 1,914 | 1,914 | 1,914 |
| Mixed terms and paths | 30 | 12 | 24,813 | 19,799 | 20,709 |

The annotated variant saves 14.44% on name probes. After removing annotations
and restoring the original budget estimate, both variants reproduced every
original byte, including order, coverage and file-only matches. Recompute
the estimate from a zero placeholder as in the public budget code and
check the final character cap. The extra symbol read in this diagnostic
has no measured production cost yet. Next, compare compact with and without
qualification on ambiguous cross-file tasks, tracking first-choice accuracy.

## Reproduce

Use the [Codex protocol](CODEX_AB.md) and a fresh private directory.
Index the [cycle 48 Go inputs](../engine/GRAPH48.md#reproduce) for Gin,
Prometheus and pflag, plus the ascii 1.1.0 and httpdate 1.0.3 crates.
Map the project names in TASKS to absolute roots in `.ai/roots.json`.
Keep the same SYNAPSE_DATA_DIR throughout the trial. Use Python 3.14 and
tiktoken 0.14.0. Run the trial62, trial63 and orient62 unit tests first.

Run `python -m research.benchmarks.trial63 .ai/batch prepare .ai/roots.json`.
Give sessions a/b inspection and c/d orientation. Run tasks 1–6 with
one show, up to six follow-ups and one answer each. Allow inspect with
one to three handles or a handle and line, orient with up to eight terms
and read with file, first line and count up to 60. Submit two ordered
[file, line] pairs in sites and a short behavior answer in fact. Run blind,
write boolean verdicts to scores.jsonl, then run join. The gateway uses
read-only core calls with the server instructions and tool docstrings.
The test excludes MCP transport, initialization and tool discovery.

For the separate offline check use the [cycle 62 inputs](../navigation/ORIENT62.md#cpu-and-reproduction)
with `python -m research.navigation.replay63 "$cs_pairs" "$go_pairs" "$rust_pairs"`.
