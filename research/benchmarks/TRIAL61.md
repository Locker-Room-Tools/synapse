# Cycle 61 · Recovery and name collisions

Keep both projections experimental. The smaller inspection saved reply
tokens on every path task, with four more manual reads and one incorrect
call line. Savings from exact lookup nearly vanished on misspelled names.
The larger mechanical replay identified a way to avoid hiding candidates
when an approximate query happens to be another declaration's exact name.

## Interactive diagnostic

[Eight projects](follow61.py) outside the [cycle 60 agent trial](TRIAL60.md)
supply eight compiler-backed path questions and eight independent name
questions. The projects are part of the existing mechanical replay.
Two are C# and six are Rust. This sample is small and language-skewed.

Four isolated GPT-6.1 Terra reviewers at xhigh alternated arms by task.
Two traced call expressions between endpoints after an unsuccessful path
query. Full used the original inspection. Both kept the two source windows
and one-hop evidence, dropping neighboring declarations and extra metadata.
Two other reviewers located declarations, starting with ordinary orientation
or the compact exact page. The first four supplied names have multiple
matches. The last four have zero case-sensitive exact matches.

Each initial reply allowed up to six follow-ups using real single-handle
inspection, orientation or a read of up to 60 lines. In a separate path
pilot a reviewer reported losing parts of two questions to combined shell
output truncation. Exclude that entire pilot. Two fresh reviewers received
one request per shell and tool call with a 7,000-token output allowance.
All 90 logged replies in the scored run replayed identically with no
rejected actions. Counts use o200k_base on reply strings including initial
question wrappers, excluding earlier path attempts, request text, agent
reasoning, shell output framing and final answers.

| Arm | Initial | Follow-ups | Total | Calls | Inspect | Orient | Read | Locations | Facts | Both checks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 16,294 | 10,282 | 26,576 | 22 | 7 | 0 | 7 | 8 | 8 | 8 |
| Both | 10,701 | 8,101 | 18,802 | 23 | 4 | 0 | 11 | 7 | 8 | 7 |
| Normal | 5,418 | 11,291 | 16,709 | 22 | 6 | 4 | 4 | 7 | 8 | 7 |
| Exact | 2,174 | 12,464 | 14,638 | 23 | 8 | 4 | 3 | 8 | 7 | 7 |

Calls include eight initial requests per arm. The three action columns
count follow-ups only. Each quality column has a denominator of eight.

| Project | Full | Both | Supplied identifier | Normal | Exact |
| --- | ---: | ---: | --- | ---: | ---: |
| MediatR | 3,902 | 2,197 | Handle | 2,536 | 1,403 |
| FastMember | 2,239 | 1,864 | Create | 1,840 | 1,297 |
| base64 | 4,748 | 2,136 | new | 2,056 | 1,722 |
| httparse | 3,175 | 2,488 | parse | 1,658 | 1,701 |
| itoa | 2,944 | 2,524 | div_mod100 | 1,428 | 1,189 |
| matchit | 3,304 | 2,617 | normalize_param | 1,637 | 2,117 |
| memchr | 3,308 | 2,905 | Find | 2,893 | 2,922 |
| ryu | 2,956 | 2,071 | formatfinite | 2,661 | 2,287 |

Compare ordered call lines to compiler routes, allowing any site for
each edge on one complete route. For lookups require the literal declaration
line. A separate Terra reviewer graded shuffled, manually transcribed
behavior answers against a key prepared before collection finished, with
no reviewer names, arms or citation scores.

- Both saved 29.25%. In FastMember it cited blank line 63 in TypeAccessor.cs
  for CreateNew at line 64. One miss cannot distinguish a formatting effect
  from a counting error. The extra reads warrant testing numbered excerpts.
- Exact saved 12.39% overall. Ambiguous names went from 8,090 to 6,123
  tokens (−24.31%). Inexact names went from 8,619 to 8,515 (−1.21%).
  Normal cited the indexed doc comment at line 629 for Response::parse,
  one line before the declaration. The judge deducted an Exact answer
  for ryu that correctly described caller responsibility and unspecified
  output but omitted the explicit statement that the method skips the
  check. Accepting that implication would give Exact eight correct facts.

Claude Code was signed out. The planned Sonnet 5 evaluation did not
run. Later trials use the [Codex runner](CODEX_AB.md). Do not combine the two
experiments' percentages or infer a speedup from reply tokens.

## Mechanical control for names

Deduplicate the endpoints of the 6,849 [cycle 59 pairs](../engine/INSPECT59.md)
by project and handle. The resulting 2,045 targets span 15 projects. Issue
one lookup per target with the declaration name, one with the last
character removed, and one with case swapped. The artificial variants
stress spelling errors. Their frequency says nothing about real agents.

[Compare four policies](lookup61.py) with the same compact page as the
agent trial. Exact always uses the page. Complete uses it only for nonempty
untruncated results. Preserve additionally requires at least one ordinary
candidate and every ranked and weak handle to remain present. Otherwise
return the original orientation. The selector never sees the expected
handle. Count only the selected evidence JSON, without the question.
The simulation computes both alternatives and measures no runtime benefit.

| Input | Policy | Compact replies | Tokens | Ranked target | Visible incl. weak | Previously visible lost |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Whole | Normal | 0 | 1,148,911 | 1,815 | 1,920 | 0 |
| Whole | Exact | 2,045 | 644,720 | 1,991 | 1,991 | 19 |
| Whole | Complete | 1,832 | 623,743 | 1,896 | 1,932 | 0 |
| Whole | Preserve | 931 | 1,016,464 | 1,872 | 1,932 | 0 |
| Prefix | Normal | 0 | 675,182 | 1,465 | 1,491 | 0 |
| Prefix | Complete | 26 | 658,302 | 1,455 | 1,481 | 10 |
| Prefix | Preserve | 3 | 674,889 | 1,465 | 1,491 | 0 |
| Case swap | Normal | 0 | 1,079,823 | 1,663 | 1,783 | 0 |
| Case swap | Complete | 6 | 1,074,442 | 1,659 | 1,777 | 6 |
| Case swap | Preserve | 0 | 1,079,823 | 1,663 | 1,783 | 0 |

For both perturbed sets Exact alone returns zero intended targets by
construction. Falling back only on empty or truncated pages can still
hide the intended declaration. For example, ryu contains both div100 and
div10. In bytes a request for LEN misses len.

Preserve saved 11.53% on whole names with 12 additional visible targets.
It retains candidate handles by construction. The result does not cover
path-only matches, metadata, agent interpretation or the cost of computing
two projections. Next test an implementation that reuses ordinary search
results and preserves matched files and coverage, then measure CPU and
follow-ups before considering a public change.

## Reproduce

Use the [previous trial setup](TRIAL60.md#reproduce) with the project
keys in follow61.py. Substitute research.benchmarks.follow61 for follow60,
sessions a/b for paths, p/q for lookups and task numbers 1 through 8.
Ask for ordered file/line call expressions or the actual declaration
line, plus a short behavior answer and locations of evidence. Use separate
shell calls. The summary checks the four sessions and task counts.

For the mechanical replay use the original 6,849 pairs only. Write one
JSON array per line with the absolute indexed root and two-element
handle array as the first two fields. Use the original read-only indexes.

```sh
uv run --offline --frozen --extra dev --extra events --with tiktoken==0.14.0 python -m research.benchmarks.lookup61 "$cs_pairs" "$go_pairs" "$rust_pairs"
```
