# Cycle 54 · Skip impossible Rust imports before checking ancestors

The [previous profile](COLD53.md#repeating-tokio) exposed a rise in
attribute checks. In `rust_module`, an imported call walked its syntax
ancestors to exclude conditional definitions and nested scopes. Only
later did the file resolver reject a bare import whose first component
was absent from the crate root's declared children.

[The early check](../../src/synapse/core/indexing/rust_modules.py)
applies this necessary condition after collecting declarations in the
current file. A bare prefix could only succeed at the crate root, so
rejecting it when absent locally is safe under the existing file-module
rules. Keep `crate`, `super` and `self` on their original path. Keep the
downstream checks for aliases and exports. Editing a caller to declare
a child makes its candidate eligible again, even if the declaration
appears after the use. A [watch test](../../tests/core/indexing/test_rust_modules.py)
changes both caller and callee and checks that dependencies reappear
and disappear when required.

## Why avoid a cache here?

Use the [two Rust source archives and environment](COLD53.md) at
`60550da`. For each Rust parse, call four versions of `rust_module`
with the same tree, symbols and captures. Alternate forward and
reverse order by file. The memo variant keeps a dictionary per file
keyed by parent node ID for the `_safe(parent)` calls in the ancestry
walk. Cache both outcomes. The early check is the isolated change
`ed212f7`. In separate untimed calls, count all `_safe` invocations
and distinct node IDs per file, including declaration checks.

| Input | Rust files | Attribute checks | Distinct nodes | Candidate sites removed |
| --- | ---: | ---: | ---: | ---: |
| Tokio | 813 | 69,741 → 30,051 | 51,042 → 24,426 | 965 |
| Clap | 336 | 38,509 → 16,269 | 25,757 → 12,124 | 276 |

Sum of process CPU in this function, in milliseconds, one sweep per variant.

| Input | Original | Memo | Early check | Both |
| --- | ---: | ---: | ---: | ---: |
| Tokio | 259.0 | 255.8 | 219.8 | 226.6 |
| Clap | 111.2 | 109.5 | 91.5 | 94.0 |

The memo saved little on its own and added overhead after the early
check. Retain the early check alone. Its local improvement of 15–18%
does not predict overall indexing latency.

## Isolated cold builds

Compare `60550da` with `ed212f7` using [the cold driver](COLD53.md#method)
in ABBA BAAB order. Only regular archive files are present. All 813
Tokio and 415 Clap inputs are indexed, including non-Rust files.
The [normalized snapshot](multi45.py) matched for symbols, files,
relations, metadata, extraction fingerprint and the FTS probe. Only
import facts differed. Tokio dropped 1,534 `dep:path` rows and
Clap dropped 194. Neither added new rows. These checks isolate the
optimization before adding new call rules.

| Project | Median CPU ms | CPU ranges ms | Main database KiB |
| --- | ---: | ---: | ---: |
| Tokio | 5,109 → 3,976 | 3,059–5,259 / 2,958–5,368 | 58,004 → 57,776 |
| Clap | 1,903 → 1,785 | 1,670–2,246 / 1,701–1,850 | 37,632 → 37,608 |

Host load varied between processes. The overlapping ranges and the
small sample make timing differences tentative. The work and storage
counts are more useful evidence for keeping this change.

## Integrated build

Compare cycle 53 with the combined writer 42 (`3e9a835`), including
the additional [associated calls](RUST54.md). Run BAAB ABBA during
the test suite and ABBA BAAB once it stops. Each pair below gives
medians from four fresh processes per revision. Other activity on
the host was uncontrolled.

| Input | CPU ms during tests | Wall ms during tests | SQLite KiB |
| --- | ---: | ---: | ---: |
| Tokio | 6,919 → 6,742 | 9,804 → 8,771 | 58,004 → 57,780 |
| Clap | 2,041 → 2,570 | 2,149 → 2,922 | 37,632 → 37,620 |

| Input | CPU ms after tests | Wall ms after tests | Peak RSS MiB after tests |
| --- | ---: | ---: | ---: |
| Tokio | 4,181 → 4,377 | 4,612 → 5,373 | 84.3 → 81.2 |
| Clap | 2,507 → 2,062 | 2,977 → 2,245 | 104.6 → 105.5 |

The CPU direction reversed on both projects. Tokio went from −2.6%
to +4.7%, and Clap went from +25.9% to −17.8%. Counts and file
sizes repeated. No overall speed change is established. Use a
dedicated runner and paired trials with a warmup to distinguish the
additional associated-item processing from ordinary timing variance.
