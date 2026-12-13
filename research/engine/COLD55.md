# Cycle 55 · Paired full builds

Use [cold_pair](cold_pair.py) with the [pinned Tokio and Clap
archives](COLD53.md#method) and the same installed grammars on all
revisions. Supply each checkout's `src` directory. Run from cycle 55
so that every revision uses the same harness.

```sh
python -m research.engine.cold_pair --cross-version --warmup \
  "$CYCLE54/src" "$CYCLE55/src" "$TOKIO" "$CLAP" > paired55.jsonl
python -m research.engine.cold_pair --cross-version --warmup \
  "$CYCLE53/src" "$CYCLE54/src" "$TOKIO" "$CLAP" > paired54.jsonl
```

Pair zero warms the filesystem cache and checks the outputs. Exclude
it from all timings. Each of four measured pairs runs the two arms
back to back per project in AB, BA, BA, AB order. Each invocation gets
a fresh Python process and an empty index directory. Time the forced
index with phase counters enabled. Keep consistency checks outside
the timed section. Compare file paths, languages and hashes across
both arms. Require repeatable symbol and relation digests, repository
map and FTS probes within each arm. Omit `--cross-version` for changes
that promise identical outputs. Every build checks SQLite integrity,
foreign keys and external FTS content.

For each pair, sum seconds across both projects per arm, then compute
100 × (candidate / base − 1). Negative values mean less time. Use
the median of these paired deltas. Keep individual results visible
because a median can hide reversals. The existing command without
`--warmup` keeps its previous output and run order.

## Local measurements

Apple M4 on AC power, macOS arm64, Python 3.14.4, hash seed zero.
Ran serially after both Python suites, the compiler comparisons and
the navigation replays finished. This host also ran other applications.
An earlier A/A run on 91 Chi files during other work showed an apparent
−8.4% paired CPU change between two copies of the same revision. Do
not use that run as a correction factor for different projects.

### Cycle 54 to 55

Compare `ce0f0c0` and `2e99429` on 1,228 files. All four measured pairs
plus the warmup produced identical graph, map and FTS digests across
revisions on both projects. The new Rust rules changed other inputs,
including [memchr](RUST55.md).

| Project | Median CPU ms | Median wall ms | Median peak RSS MiB | Main database KiB |
| --- | ---: | ---: | ---: | ---: |
| Tokio | 3,029 → 2,906 | 3,110 → 3,030 | 89.2 → 89.3 | 57,780 → 57,780 |
| Clap | 1,702 → 1,626 | 1,783 → 1,667 | 107.6 → 106.2 | 37,620 → 37,620 |

| Metric | Pair 1 | Pair 2 | Pair 3 | Pair 4 | Median |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPU | +1.1% | −8.7% | −6.4% | −4.7% | −5.6% |
| Wall | +1.2% | −10.1% | −6.5% | −4.6% | −5.6% |

The first pair went the other way. This sample provides no evidence
of a consistent slowdown and is too small to claim a speedup.

### Repeating cycle 53 to 54

Compare `60550da` and `ce0f0c0` with the same procedure. The expected
graph changes and the Clap map change repeated within each arm.
Search probes matched across revisions. Main SQLite files went from
58,004 to 57,780 KiB on Tokio and 37,632 to 37,620 KiB on Clap.

| Metric | Pair 1 | Pair 2 | Pair 3 | Pair 4 | Median |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPU | −9.2% | −13.9% | +4.7% | +31.5% | −2.2% |
| Wall | −11.1% | −12.5% | +8.8% | +38.4% | −1.1% |

Tokio alone ranged from −18.9% to +54.1% CPU. Keep the final pair
in the result. A warmup and alternating order alone cannot resolve
the [earlier timing reversal](COLD54.md#integrated-build). Repeat
on a dedicated host with stable power settings and an A/A control
on the same two projects before drawing performance conclusions.
