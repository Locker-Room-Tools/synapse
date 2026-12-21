# 0.9 cycle 19 · Go package evidence

A [two-package Go module](native19.py) exercised the shared evidence
contract through a separately built [Go helper](../../backends/go/main.go).
One generation supplied six static calls and one interface declaration.
The latter opened at the interface method and contributed no trusted
hop. Provider facts stayed in memory. Public navigation remained unchanged.

## Selection and binding

The helper uses `go/packages` to load typed syntax for the main module.
The driver first requests a description with the module root, GOOS,
GOARCH and build tags. The description includes the compiler version,
import graph and active source files. The driver uses that JSON as the
build identity and captures local Go files and `go.mod` before analysis.
The helper checks the module hash and hashes the exact parser inputs.
The [adapter](../../src/synapse/core/semantics/go.py) compares the
evaluated graph with the selected build and rejects malformed spans,
duplicate sites, inconsistent owners and inactive files.

The helper uses `typeutil.StaticCallee` to select static functions and
methods. An interface call with a method object from `typeutil.Callee`
keeps only its declaration. The caller and target name ranges use
physical UTF-8 byte offsets, including after a non-BMP character.
Synapse checks the indexed declaration, owner and reference at the site
before admitting a path. Compiler output never changes structural rows.

The first run lost all three calls from `main()`. The package container
and function both matched the name and enclosed the owner location.
[Binding](../../src/synapse/core/semantics/evidence.py) now checks the
syntax node's name and exact declaration span before testing uniqueness.
This preserves the rejection of a recursive use passed as a declaration.
The [regression test](../../tests/core/semantics/test_go.py) checks the
actual function handle and source relation.

## Results

The caller used an aliased import, a chained factory result and a
separate interface call. An unrelated receiver also defined `Run`.
The driver checked exact handles along both two-hop paths, opened
`Make` in the other package and rejected the unrelated receiver, the
other concrete method and the excluded build file as destinations.
Independent `go run` executions in another tree produced the last column.

| Input | Target of `svc.Make().Run()` | Source of `svc.Selected()` | Direct, interface, tagged |
| --- | --- | --- | --- |
| Original | Blue.Run | normal.go | 11, 11, 33 |
| Factory edit only | Green.Run | normal.go | 22, 11, 33 |
| Original with `special` | Blue.Run | special.go | 11, 11, 44 |

At `r.Run()` the static method remained `Runner.Run` in all three cases.
The test program supplied a Blue value at runtime. The graph did not
infer a concrete dispatch from that observation.

### Refresh

The shared event watcher tracked atomic saves with unchanged caller
bytes on macOS arm64, Go 1.26.2 and x/tools v0.53.0. The driver polled
every 10 ms and checked both the receiver path and the tagged path.
An explicit description took 178.4 ms for the default build and 64.6 ms
for the tagged build. The first generation took 297.2 ms. Each query
runs a new helper. These are individual observations on a small fixture.

| Change | Updated factory source, ms | Verified paths, ms |
| --- | ---: | ---: |
| Switch factory to Green | 65.2 | 136.3 |
| Revert to Blue | 54.2 | 105.8 |
| Select the previously described special build | — | 159.0 |
| Restore a missing factory file | 67.1 | 103.8 |

A build switch after analysis and before publication discarded a late
result. Removing the required factory withdrew the generation while
structural caller source remained readable. Restoring it recovered
without a second edit. Clean indexing, a new description and a fresh
provider query reproduced the final state. The wheel replay also rejected
a changed on-disk input and a newly added undeclared file under a frozen
snapshot. The Rust delayed writer and both Roslyn controls passed.

## Reproduction

Use an installed Go 1.26 toolchain, the modules from
[go.mod](../../backends/go/go.mod) in the local module cache, the Go
grammar and the worktree Python environment with the events extra.
The Go executable is separate from the Python wheel.

```sh
b="$PWD/.ai/cycle19"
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
```

## Boundaries

Activation requires an explicitly trusted local module. The control
uses only packages in the main module. A separate import of `strings`
returned an unsupported external import gap. An uncached module returned
an incomplete package gap. Both withheld facts. Support standard library
and cached dependency metadata before a wider repository replay.

The helper skips function literals, calls through function values,
builtins and explicitly indexed generic expressions. Tests, cgo, workspace
mode and native Windows were outside this run. A changed package graph
needs a fresh description. The caller remains responsible for changes
outside the declared inventory, including toolchain or environment changes.
