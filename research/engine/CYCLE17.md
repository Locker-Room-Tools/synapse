# Cycle 17 · Forced indexing across five languages

Compare cycle 15 (`6be0c0f`) with cycle 16 (`2c8f60f`). This extends the
[C measurements](C16.md) to the shared reference changes. The C query
and conditional recovery changes do not run on these language inputs.

## Results

Median seconds per pass. Sum projects **within each pass** before taking
the median. A CPU win means the candidate used less process time than
the baseline in that pair. Each project used its own index.

| Snapshot | Files | CPU before → after | CPU change | CPU wins | Elapsed before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPython standard library | 655 | 10.138 → 9.814 | −3.2% | 3/4 | 10.830 → 10.619 |
| Synapse | 174 | 1.499 → 1.472 | −1.8% | 2/4 | 1.568 → 1.549 |
| VS Code base and editor | 1,447 | 7.060 → 6.790 | −3.8% | 1/4 | 7.851 → 7.530 |
| Four C# projects | 562 | 3.953 → 4.178 | +5.7% | 0/4 | 4.177 → 4.656 |
| Four Go projects | 392 | 1.442 → 1.359 | −5.7% | 4/4 | 1.521 → 1.466 |
| Four Rust projects | 1,327 | 4.319 → 4.048 | −6.3% | 4/4 | 4.816 → 4.491 |

Go and Rust improved in each pair. The VS Code median is misleading
in isolation. Three pairs were slower and the median of the four paired
CPU changes was +1.9%. Neither TypeScript nor Python shows a consistent
whole-build gain here. The C# aggregate was slower in every pair.
Scriban had the largest median CPU increase (+10.0%) with two wins and
two losses. Dapper rose 2.4%. MediatR and fast-member fell 2.5% and 1.7%.

All 120 builds across 4,557 indexed files passed SQLite quick checks,
foreign-key checks and FTS integrity against stored symbols. Every root
retained the same digest of all symbol and relation rows, the stored
repository map and six ranked FTS search probes across all eight builds.
These checks cover indexing. They do not measure navigation latency or
compiler accuracy.

## Isolating shared work

To reduce drift from host load, interleave implementations in one process
as in [the parser comparison](parser11_pair.py). Use the cycle 16 pipeline
and load the cycle 15 parser with its own resolution module. For each file,
run both versions of `parse_source` on identical bytes, then compare
`build_reference_relations` on the same captured arguments during
reconciliation. Warm both functions on the first input. Alternate ABBA
and BAAB by file and divide accumulated process time by two. Compare the
resulting relation lists before returning the candidate rows to the
pipeline. All lists matched. The paired stage timings exclude SQLite writes.

| Group | Parse CPU ms | Build reference relations CPU ms |
| --- | ---: | ---: |
| VS Code | 3,088 → 3,073 | 405 → 304 |
| Go | 590 → 587 | 82 → 56 |
| Rust | 1,790 → 1,769 | 254 → 163 |
| C# first pass | 1,506 → 1,503 | 597 → 609 |
| C# second pass | 1,516 → 1,498 | 576 → 584 |

The C# resolution difference of 8–12 ms accounts for only a small fraction
of the 225 ms whole-build median gap. The source of the remaining difference
is unresolved. Slow Scriban passes also spent more CPU writing relations,
where the two revisions use identical code.

## C# follow-up experiment

In a cycle 16 cProfile run on Scriban, `binds_name_at` ran 16,836 times
and took 283 ms cumulatively. It scans the bindings of the whole file.
`declared_type_at` and `rebinds_name_at` also filter bindings by name.

A local experiment grouped each file's bindings by exact name once per
call to `build_reference_relations`. Each group kept the original order,
positions, parameter flags and shadowing checks. Use a temporary FileScope
per group for the three lookups and delegate other operations to the
original scope. Missing names return no binding. Include group construction
in the timed interval. Compare against unchanged cycle 16 in alternating
ABBA and BAAB order on the same arguments.

| Project | Sites | Reference phase CPU ms before → grouped |
| --- | ---: | ---: |
| Dapper | 19,353 | 353 → 180 |
| MediatR | 10,890 | 78 → 60 |
| Scriban | 27,530 | 322 → 196 |
| fast-member | 1,843 | 15 → 11 |
| Total | 59,616 | 768 → 448 |

All resulting relations matched. The 41.7% reduction applies to this
phase in one separate experiment. It includes a different amount of host
contention from the runs above. The prototype stays outside the product.
Before adoption, check full builds, peak memory, incremental edits,
shadowing, reassignment and compatibility with other languages.

## Inputs and verification

- Synapse uses the [cycle 5](CYCLE5.md) snapshot from `b6ee279`.
  VS Code uses the [cycle 8](CYCLE8.md#reproduce) root containing both
  `src/vs/base` and `src/vs/editor`.
- For C#, Go and Rust, take all four pinned projects per language from
  [projects.tsv](../benchmarks/projects.tsv), including the holdout.
  Verify the PAX commit comment in the cached archive. Copy regular files
  ending in `.cs`, `.go` or `.rs` for the relevant language, stripping the
  archive's top directory. Preserve paths and bytes. Use separate roots.
  These are larger than the [48-file samples](../benchmarks/PRIMARY.md).
  The crawler indexed 2,281 of 2,285 source files across these 12 roots.
- The additional Python root uses the locally installed CPython 3.14.4
  standard library. Copy regular `.py` files from `sysconfig.get_path("stdlib")`
  with paths relative to that directory. Skip symlinks and path components
  named `test`, `tests`, `site-packages` or `dist-packages`. Its
  [content fingerprint](../benchmarks/corpus.py) is
  `483a3dddc8ed2c61b223de72c7e7876805fe5598c8b4ae99867c9ecbd8a19978`.

## Reproduction

Use an editable dev environment with installed grammars. This run used
Python 3.14.4, SQLite 3.50.4 and macOS arm64. Prepare the local roots
above. Supply one or more root paths as positional arguments after the
two source directories.

```sh
d=$(mktemp -d)
mkdir "$d/A" "$d/B"
git archive 6be0c0f src | tar -xf - -C "$d/A"
git archive 2c8f60f src | tar -xf - -C "$d/B"
python -m research.engine.cold_pair "$d/A/src" "$d/B/src" "$@" > "$d/builds.jsonl"
```

[The paired runner](cold_pair.py) runs [cold10](cold10.py) in a fresh
interpreter and empty data directory for each build. It alternates AB,
BA, BA, AB per project with a fixed Python hash seed. Each JSON line
records a build. The last line gives median CPU and elapsed seconds
for the whole group. The first 14 roots used the same cold10 command
and order via a shell loop. The CPython run used the paired runner
directly. The timed interval includes the forced build with phase probes. It excludes process startup and digest checks.
The OS file cache and machine load are uncontrolled. Compare within
this experiment. Four pairs cannot establish small timing effects.
