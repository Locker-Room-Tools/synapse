# Cycle 51 · Profiling cold builds

Repeat the three slower [cycle 50 samples](RC50.md) with adjacent
comparisons. The previous cold median increases were 25 ms on cJSON,
51 ms on Cobra and 170 ms on Dapper. The repeat shows the clearest
relative cost on Cobra. The C and C# timing ranges overlap substantially.

| Fresh index, ms | RC2 wall | Writer 38 wall | RC2 CPU | Writer 38 CPU |
| --- | ---: | ---: | ---: | ---: |
| cJSON | 203.6 | 209.4 | 194.5 | 199.7 |
| Cobra | 155.4 | 183.2 | 146.2 | 175.4 |
| Dapper | 968.1 | 979.6 | 905.9 | 946.5 |

This comparison isolates the release and the cycle 50 baseline. It
does not include the new language rules introduced in cycle 51.

## Phase attribution

One additional CPU profile per arm and project produced these cumulative
times in milliseconds. Profiling adds substantial overhead. Compare hot
paths within each run. Nested measurements overlap and cannot be added
to estimate a speedup.

| Project | Parsing RC2 → 38 | Reference reconciliation | Within reconciliation, building relations |
| --- | ---: | ---: | ---: |
| cJSON | 252 → 228 | 56 → 66 | 26 → 29 |
| Cobra | 172 → 234 | 62 → 76 | 29 → 32 |
| Dapper | 941 → 991 | 1,115 → 1,274 | 948 → 1,052 |

- Cobra spent 23 profiled ms on receiver discovery, including 909
  lexical selector checks. Same-file function checks took 43 → 57 ms.
  The richer resolver also produced 345 more trusted rows on this input.
- Dapper spent 48 profiled ms in 744 constructor checks, and 220 ms in
  method resolution compared with 205 ms on RC2. The broader
  `resolve_reference` path took 537 → 561 ms across 11,950 calls.
  Next separate lookup tracking and repeated signature checks by type.
- cJSON has no single clear new bottleneck. A larger C corpus and a
  longer controlled run would be more informative than a new SQL index.

## Reproduction

Use the [same archives and environment](RC50.md#reproduction).
Run the [single-build driver](cold51.py) from this tree. Set `source`
to the directory containing the desired Synapse package, with this
checkout second on the import path.

```sh
PYTHONPATH="$source:$PWD" PYTHONHASHSEED=0 \
  python -m research.engine.cold51 cobra "$ARCHIVES"
```

For each of cJSON, cobra and Dapper, use a fresh process for every
sample, in the order ABBA BAAB ABBA. A is the installed RC2 source
and B is `7dd7920`. Take the median of six builds for each arm.
File copying, interpreter startup and imports precede timing. The OS
filesystem cache stays warm. Use `--profile` separately. The profile
reports call counts, self and cumulative CPU seconds by function name
with a 3 ms cutoff. Only compare unambiguous function names.

## Cycle 51 follow-up

For a single ASCII identifier shadow, check set membership directly.
Keep regular expression splitting and normalization for patterns,
non-ASCII identifiers and raw Rust names. Replay captured arguments
to `local_function_targets` on 33 Cobra and 32 serde_json files containing
shadow captures. Recreate the package call set on each invocation,
compare the returned targets and package call offsets to the same code
with the regex path forced, then time ten ABBA rounds using process
CPU. All outputs agreed. Median CPU per group of files fell from
19.31 to 17.91 ms on Cobra and 13.76 to 12.74 ms on serde_json.
This isolates the binding check in a warm interpreter.

A separate cold run compared A (`7dd7920`) with B (`3cf7687`) in
order ABBA BAAB. This includes all new language rules and the fast
path. Host load differed substantially from the first experiment.

| Project | Wall A → B, ms | CPU A → B, ms | CPU range A | CPU range B |
| --- | ---: | ---: | ---: | ---: |
| cJSON | 407 → 456 | 377 → 410 | 349–491 | 336–541 |
| Cobra | 355 → 357 | 333 → 337 | 300–375 | 286–389 |
| Dapper | 1,591 → 1,643 | 1,510 → 1,566 | 1,306–1,723 | 1,112–1,982 |

The full-build medians increased on all three projects, with overlapping
ranges and four samples per version. The local reduction is too small
to establish an end-to-end gain. Repeat on a quiet host, especially
for cJSON where the new language rules should have very little effect.
