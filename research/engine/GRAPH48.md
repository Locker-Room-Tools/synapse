# Cycle 48 · Which Go calls reach the graph?

The [cycle 47 replay](GRAPH47.md) measured paths between already
connected symbols. Here the denominator comes from Go's type checker.
**All 379 trusted calls had the right site, caller and target. They
covered 379 of 1,308 eligible sites (29.0%)**, including 116 of 457
cross-file sites (25.4%). The missing calls were 927 concrete method
selections and two functions from another selected package. All 929
misses retained neutral references.

| Inputs | Active files | Eligible | Trusted hits | Cross-file hits / eligible | Receiver probe hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Chi and middleware | 36 | 183 | 71 | 37 / 65 | 49 |
| Cobra root | 13 | 511 | 128 | 70 / 194 | 218 |
| pflag | 42 | 602 | 172 | 9 / 197 | 262 |
| Prometheus client subset | 4 | 12 | 8 | 0 / 1 | 1 |
| Gin subset | 4 | 0 | 0 | 0 / 0 | 0 |
| Total | 99 | 1,308 | 379 | 116 / 457 | 530 |

## Independent evidence

The [checker](graph48.go) parses active production files selected by
`go list`, type-checks each selected package in dependency order and
shares checked packages so imported declarations keep physical positions.
Other dependencies supply compiler exports. A positive requires an
identifier in call position, a named caller outside function literals
and a concrete function or method declaration in the selected packages.
Use the original declaration for instantiated functions. This describes
static binding in one build configuration. Dynamic dispatch, execution
and test coverage are outside the claim.

The [comparison](graph48.py) forces a fresh index over each whole source
tree, including tests. Filter predictions only by active **caller**
file. Match physical relative path, one-based line and UTF-8 byte column
at the called identifier. Check the caller and target paths and exact
zero-based byte offsets of both `func` declarations, plus target name.
Reject duplicate keys. Count only exact or scoped invocation rows as
trusted. A reverse pass retained unmatched trusted rows as extras.
There were no extras or incorrect trusted rows.

Of 3,483 AST call expressions, 53 had no usable identifier, such as a
directly invoked literal. Another 440 had no eligible caller, including
132 targeting concrete declarations. The remaining 2,990 comprised the
1,308 positives and **1,682 controls**. These covered 928 outside
functions or methods, 593 builtins, 101 conversions, 42 indirect calls
and 18 local interface selections. No control became a trusted call.
The two controls without a reference called functions stored in a slice
at Chi's `chain.go:43` and `:45`.

| Compiler target | Trusted | Correct unique-name hint | Ambiguous | Unresolved |
| --- | ---: | ---: | ---: | ---: |
| Same-package function | 379 | 0 | 0 | 0 |
| Same-file method | 0 | 313 | 249 | 26 |
| Cross-file method | 0 | 144 | 195 | 0 |
| Imported function | 0 | 2 | 0 | 0 |

## Why keep hints separate?

Among named callers, taking every unique-name function or method hint
at these expressions would add 459 correct and **57 wrong** edges.
Of the wrong hints, 42 occurred on external targets and 15 on conversions.
Nine pointed to test declarations. Examples use one-based byte columns.

- Chi `middleware/profiler.go:23:11` calls `chi.NewRouter`. The neutral
  hint identifies the right function at `chi.go:62`.
- Chi `context.go:26:16` calls `ctx.Value` on `context.Context`.
  The hint picks the unrelated method on `endpoints` at `tree.go:139`.
- Chi `mux.go:323:23` converts a literal to `http.HandlerFunc`. The hint
  picks `Middlewares.HandlerFunc` at `chain.go:18`.
- Cobra `cobra.go:124:33` calls `av.String()`. The hint picks
  `customMultiString.String` at `completions_test.go:680`.

## A narrower opportunity

For an unparenthesized `r.M()` inside a method whose receiver is named
`r`, look up a method named `M` declared on that receiver's spelled
type in the active package. Strip pointer syntax and omit generic
receiver types. The probe reads Go ASTs without type facts and uses
the compiler-selected file set. Compare its targets to `go/types`.

All 530 attempts matched, including 164 cross-file sites. Of these
cross-file sites 84 were ambiguous and 80 had correct hints. Cobra's
`bash_completions.go:685:23` has an ambiguous `c.Name()` resolved by the
probe to `(*Command).Name` at `command.go:1541`. pflag alone supplied
116 cross-file hits, so the mix matters.

**Do not promote this rule.** In the [compiled control](test_graph48.py)
both `A` and `B` declare `Run`. Inside `func (a *A) call()` the probe
correctly binds `a.Run()`, then still picks `A.Run` for
`{ a := B{}; a.Run() }`. Only spelling was checked. The compiler picks
`B.Run`. The probe also abstains on a promoted method of an embedded
type. Next test lexical shadow vetoes and competing build variants
against the full indexed package before considering a runtime change.
The fixtures also check an aliased generic call, byte columns, a line
directive, duplicate sites, and deliberately shifted endpoint and site
coordinates.

## Reproduce

2026-12-13, `3b55491`, Apple M4, darwin/arm64, Go 1.26.2, Python 3.14.4,
tree-sitter 0.27.0 and language pack 1.28.1 with the Go grammar installed.
Two site dumps per input gave identical bytes. The local Go module and
build caches were available. Missing cached dependencies exclude Cobra
docs, Gin root and most of Prometheus. Gin contributes only controls.
No compiler or dependency changes ship in the indexer.

Unpack each trusted archive into its own disposable root with its
top-level directory stripped. Use the same complete snapshots for the
index. The revisions come from the tar archive comments.

| Root | Revision |
| --- | --- |
| `go-chi/chi` | `7a71d40988a63728d8a700c0667325ed29fd3933` |
| `spf13/cobra` | `adbc8813901bba65827259daa8e22ff94ec1f30e` |
| `gin-gonic/gin` | `eb4d4b52e5a0cf794e915ac2a62f0b0e3c631fa8` |
| `prometheus/client_golang` | `ed651d34a6b2756e42804df42e3d42cb94ee3b14` |
| `spf13/pflag` | Copy the cached `v1.0.9` module pinned by Cobra |

From the Synapse checkout with the locked dev and events extras, use
the extracted roots below. Add `--sites` for one JSON row per joined
or missing site plus extra trusted predictions. The default summary
also reports the active file and unkeyed expression counts.

```sh
export SYNAPSE_DATA_DIR="$(mktemp -d)"
python -m research.engine.graph48 "$chi" . ./middleware
python -m research.engine.graph48 "$cobra" .
python -m research.engine.graph48 "$pflag" .
python -m research.engine.graph48 "$gin" ./codec/json ./internal/bytesconv ./internal/fs
python -m research.engine.graph48 "$prom" ./api \
  ./internal/github.com/golang/gddo/httputil/... ./prometheus/promhttp/internal
python -m pytest -q research/engine/test_graph48.py
```
