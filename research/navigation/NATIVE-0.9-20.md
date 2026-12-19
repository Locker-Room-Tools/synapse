# 0.9 cycle 20 · Go dependency coverage

The [cycle 19 helper](NATIVE-0.9-19.md) withheld an entire module on
importing `strings` or `golang.org/x/mod/semver`. Both failures reproduced
with a working offline compiler. The [updated helper](../../backends/go/main.go)
loads typed dependencies with `go/packages`. It only emits local paths for
calls whose static destinations belong to the main module.

## Dependency identity and boundaries

The description retains the compiler version, GOOS, GOARCH, tags and
selected files and imports of the main packages. It adds module versions,
Go versions, replacements and a map from external package paths to their
module paths. Standard library entries have an empty module path.
The [control](native20.py) loaded two main packages and 44 dependencies
on macOS arm64 with Go 1.26.2 and x/tools v0.53.0.

The caller captures Go sources, `go.mod` and `go.sum` when present,
including the editable replacement inside the workspace. The helper
checks module inputs and the local bytes passed to the parser. The
[adapter](../../src/synapse/core/semantics/go.py) compares the full
description before publishing. The driver preloads two configurations
and selects one based on the root manifest. A new graph requires a new
description. The caller must invalidate changes to the external toolchain
or module cache, which are assumed immutable during a run. Replacements
outside the workspace with no pinned version are unsupported.

External calls contribute an unavailable site to coverage. They never
supply an indexed destination. The fixture kept five local calls and
withheld three external sites, including the editable replacement's
factory. A local `IsValid` did not become the destination of
`semver.IsValid`. The two factories named `Make` stayed distinct. The
method called on the returned value could still be verified when its
declaration belonged to the main module.

## Checks and timings

The program imports the standard library, a pinned module from the
local cache and a separate module replaced by `./provider`. Only the
replacement factory changed during the receiver test. The caller stayed
byte-identical. An independent `go run -mod=readonly` in a separate
directory produced the following results.

| Change | Selected local method through provider | Program output |
| --- | --- | --- |
| x/mod v0.41.0 | Blue.Run | true ok 11 11 |
| Edit provider factory | Green.Run | true ok 22 11 |
| Revert factory and replace x/mod with v0.43.0 | Blue.Run | true ok 11 11 |

Each timing below starts after atomic replacement and includes 10 ms
polling. The driver waits for the indexed signature and for the verified
two-hop path through `viaDependency` separately. The configuration switch
uses a previously loaded description.

| Change | Source, ms | Verified path, ms | Source repeat, ms | Path repeat, ms |
| --- | ---: | ---: | ---: | ---: |
| Factory edit | 80.1 | 220.4 | 93.9 | 252.6 |
| Revert | 68.1 | 216.8 | 53.4 | 258.6 |
| Versioned replacement | — | 217.4 | — | 229.0 |

Explicit loads took 155–188 ms across the two runs. These are small
fixture observations. Loading typed syntax for the dependency graph
can cost considerably more on larger projects.

A late result from the replacement build was discarded after the manifest
changed back. A missing cached version and an incompatible factory both
withdrew the graph while structural source remained readable. Restoring
each file recovered the paths automatically. Separate frozen snapshots
rejected changes to the checksum file, replacement manifest and factory
source. The live graph and calls matched clean indexing and a new export.
The local Python wheel, original Go fixture, Rust refresh and both Roslyn
controls also passed.

## Real module smoke check

On a disposable copy of cached `github.com/google/uuid@v1.6.0`, the
helper selected 15 source files and reported 112 dependencies. Binding
the emitted facts in a clean index matched the structural site and
declaration for all 52 reported static calls. Eight declaration-only
sites and 86 external sites contributed no edges. This checks binding
of emitted facts. It supplies no independent recall estimate or path
score. Use a fixed, independently labelled replay next.

## Reproduction

Use the [cycle 19 environment](NATIVE-0.9-19.md#reproduction), the
installed Go grammar and a local Go module cache containing x/mod v0.41.0
and v0.43.0. Their checksums are pinned in the driver. No network access
or toolchain downloads are needed.

```sh
b="$PWD/.ai/cycle20"
mkdir -p "$b"
export GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GONOPROXY=none GOVCS='*:off'
export GOWORK=off GOENV=off GOPACKAGESDRIVER=off CGO_ENABLED=0 GOFLAGS=
(
  cd backends/go
  go mod verify
  go vet ./...
  go build -mod=readonly -o "$b/go-evidence" .
)
.venv/bin/python -m pytest -q tests/core/semantics/test_go.py
.venv/bin/python -m research.navigation.native19 "$b/go-evidence"
.venv/bin/python -m research.navigation.native20 "$b/go-evidence"
```

The helper remains separately built and explicitly activated for a
trusted project. Public navigation and the structural writer are unchanged.
Cgo, multi-module workspace mode, test variants and native Windows remain
outside the control.
