# Cycle 62 · Compact orientation from one search

On the [cycle 61 name probes](../benchmarks/TRIAL61.md#mechanical-control-for-names),
sharing field names cut reply tokens by 16.93% and UTF-8 bytes by 13.38%.
It added a median 1.25% CPU to ordinary orientation. All 6,135 replies
and 45 controls reconstructed byte for byte. Keep this experimental until
agent trials establish whether readers can use the rows as reliably.

## Representation

[Compact](orient62.py) takes one ordinary bounded JSON reply. It has no
index access. With at least two candidates, it shares a `match_fields`
array across `matches` and `weak`. Each row follows the header in order
(`h,n,k,f,l,m,t,in,ep`, omitting unused columns). Interior nulls and
missing trailing values denote absent keys. Unknown fields or explicit
nulls in candidate objects keep the original reply, as does a projection
that fails to reduce the JSON character count.

The files table, file matches, map, unmatched and crowded terms, coverage,
completion and budget stay intact. The estimate in `budget` describes the
original page. No freed space is spent on additional candidates. Existing
clients would need to handle both shapes.

## Evidence and cost

[Replay](replay62.py) deduplicates the 6,849 endpoint pairs by project and
handle. For each of 2,045 targets across 15 read-only indexes it queries
the name, the name minus its last character and the name with case swapped.
It decodes both groups and checks the entire reserialized JSON against the
original, including ordering, weak candidates and all omissions. Counts
use o200k_base on the reply strings alone. Every reply was equal or smaller
in both bytes and tokens. The implementation skips tokenization at runtime,
so the token result is empirical.

| Input | Changed | Original tokens | Compact tokens | Saved | Original bytes | Compact bytes | Ranked target | Visible incl. weak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Whole | 1,551 | 1,148,911 | 939,889 | 18.19% | 3,016,142 | 2,579,635 | 1,815 | 1,920 |
| Prefix | 1,031 | 675,182 | 581,730 | 13.84% | 1,861,588 | 1,669,061 | 1,465 | 1,491 |
| Case swap | 1,448 | 1,079,823 | 890,521 | 17.53% | 2,781,565 | 2,386,063 | 1,663 | 1,783 |
| Total | 4,030 | 2,903,916 | 2,412,140 | 16.93% | 7,659,295 | 6,634,759 | 4,943 | 5,194 |

Both representations have identical target counts. The following subsets
use case-sensitive non-import declaration counts computed once per project
outside the timed path. A collision means the altered term names another
declaration. For example, changing div100 to div10 can still produce an
exact match. The compact form retains the original alternatives and also
inherits ordinary search misses.

| Subset | Probes | Ranked target | Visible incl. weak | Original tokens | Compact tokens | Saved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Multiple whole-name declarations | 1,315 | 1,085 | 1,190 | 991,409 | 792,933 | 20.02% |
| Prefix collision | 26 | 10 | 10 | 21,760 | 17,211 | 20.91% |
| Case collision | 6 | 4 | 6 | 5,809 | 4,459 | 23.24% |

Each of the 15 indexed files without non-import declarations produced
a file match with zero declarations and no ranked or weak rows. All 15
replies passed through unchanged (1,914 tokens, 6,484 bytes). Add up to
three alphabetically first distinct target names to each path, then query
those names with one target file per project. These 30 multi-term replies
retained all matched paths and used 19,799 tokens instead of 24,813
(−20.21%) and 52,575 bytes instead of 63,097 (−16.68%).

## CPU and reproduction

Three consecutive Python 3.14.4 passes timed every single-name query with
`process_time_ns`, including repeated terms. Ordinary orientation took
12.654, 13.651 and 14.399 CPU seconds. Parsing, projecting and serializing
added 161, 167 and 180 ms respectively (1.27%, 1.22%, 1.25%). Median
per-pass mean overhead was 27.2 µs per query. Timing excludes fixture
selection, tokenization, validation and the additional controls. This
measures local CPU only. Follow-up requests and agent accuracy need a
separate comparison.

Use the original [frozen pairs](../benchmarks/TRIAL61.md#reproduce) with
`SYNAPSE_DATA_DIR` pointing to their existing indexes. Run the first command
three times. Only whole, prefix and case contribute to the main totals.

```sh
uv run --offline --frozen --extra dev --extra events --with tiktoken==0.14.0 python -m research.navigation.replay62 "$cs_pairs" "$go_pairs" "$rust_pairs"
uv run --offline --frozen --extra dev python -m pytest -q -o addopts= research/navigation/test_orient62.py
```
