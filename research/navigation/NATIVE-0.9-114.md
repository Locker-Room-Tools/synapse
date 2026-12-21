# 0.9 cycle 114 · Go path recovery

**Keep the Go helper fix and the existing MCP wording.** Seven calls
with explicit type arguments were lost before Go could resolve them.
Restoring them recovered all ten missing routes. The two-tool contract,
trust requirements and structural fallback are unchanged.

## Held-out production callers

Freeze three new modules with the [input lock](go114.json) and the
[cycle 21 protocol](NATIVE-0.9-21.md#fixed-controls). Use every cross-file
pair with a shortest static route of two or three calls and the ordered
same-name negative controls. Check the same endpoint handles, then
verify each returned hop against the independent go/types labels at
file, line and byte column. Both paths use the Go type system. The
test measures integration and static evidence, with no claim about
runtime dispatch.

| Module | Original helper | Updated helper | Negative controls rejected |
| --- | ---: | ---: | ---: |
| hashicorp/golang-lru/v2 v2.0.7 | 75/85 | 85/85 | 17/17 |
| fsnotify/fsnotify v1.10.1 | 81/81 | 81/81 | 12/12 |
| dustin/go-humanize v1.0.1 | 7/7 | 7/7 | 3/3 |
| **Total** | **163/173** | **173/173** | **32/32 in both** |

The 173 pairs share 52 callers. None start under examples. Of the
81 fsnotify routes, 26 start in the shipped command. There were no
declaration misses, scoped retrieval retries, binding failures or
unsupported hops. All 425 returned positive hops in the updated
replay matched the key. Of 205 recorded rows only the ten recovered
ones changed. For all ten original misses, default and compact inspection
returned both endpoint sources. Compact showed a first call in all ten.
This was useful source evidence but did not verify connectivity.

## Adapter and fixture diagnosis

The [helper](../../backends/go/main.go) accepted identifiers and
selectors before calling `typeutil.StaticCallee`. Explicit type arguments
place an `IndexExpr` or `IndexListExpr` around that identifier or selector.
The adapter now looks through that syntax only to find the callee's
source span. The compiler still receives the original expression.
The [regression test](../../backends/go/main_test.go) failed with zero
calls on the original code. It now finds a parenthesized single-argument
instantiation and a qualified two-argument instantiation, while ignoring
a dynamic call through an indexed function value.

The matched sites increased from 77 to 84 in golang-lru. Examples
include `NewWithEvict[K, V]` at lru.go:28 and `internal.NewList[K, V]`
at simplelru/lru.go:31. The other modules retained 139/139 and 22/22.

A second issue was confined to the [old replay](native21.py).
`GoProducer.__call__` returned facts without selected files. Its
first exclusion check returned `not-found` for the Linux endpoint.
Using `GoProducer.export` as in the production watcher preserves
membership. Assert the selected set against the lock. The initial
205 pairs used selected files only. The five controls and free starts
below ran after correcting the replay.

## Free starts

Run these five questions in order in each of two fresh
`gpt-6.2-sol` high sessions. Supply the verified-path instructions,
tool descriptions and root, with no handles or prescribed mode.
Allow six calls per question on the warm core gateway with the
updated helper. Keep the two selected Go modules in separate
workspaces. The two runs check repeatability, not a wording comparison.

| Question | Required result |
| --- | --- |
| Does root New reach simplelru.NewLRU and what callback is passed initially? | Via NewWithEvict with nil, lru.go:28 and 42 |
| Does NewWatcher reach newKqueue and which newBackend connects them? | Via kqueue, fsnotify.go:281 and backend_kqueue.go:189 |
| Does simplelru.NewLRU reach Init in internal/list.go and through which constructor? | Via internal.NewList, simplelru/lru.go:31 and internal/list.go:58 |
| Can NewWatcher reach newBackend in backend_inotify.go in this build? | `outside-build`, end excluded, zero visits |
| Can root New reach NewLRU in expirable/expirable_lru.go? | `not-found`, both in scope, no claim of general absence |

Freeze the key before grading. “No match returned” describes the
query. “Does not exist” requires further evidence. Replay the full
replies before blind fact grading by `gpt-6.1-terra` xhigh. Both
sessions confirmed delivery. Check ordered call lines, source slices
and path endpoints separately against the known controls. The initial
scorer compared the entire selector list to a pair. It missed six
valid requests that included the middle symbol. Accept a triple only
when it matches the full verified route. The facts and grades stayed
unchanged.

Both sessions passed all five tasks. Across ten answers the agents
made ten orientations and fourteen path inspections with source focus.
All six reachable tasks matched both hops and their source. All four
negative answers respected the build or search limit. Each checked
a different, reachable same-name alternative once. Neither session
polled a stable miss, asserted unsupported absence or used manual
file reads. No additional hint is justified by these observations.
No Apple or other local model ran in this cycle.

## Reproduction

Use macOS arm64, Go 1.26.2, Python 3.14.4, the installed Go grammar
and the development environment from [NEXT](../NEXT.md). Preload
the three pinned module directories and the helper dependencies
from `backends/go/go.sum`. The fsnotify module also needs
`golang.org/x/sys@v0.13.0` in the Go cache. Its checksum is in
the pinned module's go.sum. The original host lacked that dependency,
so it was fetched separately into a private module cache before
freezing labels. Labeling and navigation run offline.

Use the [cycle 21 checker and replay](NATIVE-0.9-21.md#fixed-controls)
with the new lock. For A, substitute the unmodified cycle 112
`backends/go` directory in the build step. Use a fresh directory
for each arm. The original three cycle 21 projects remain separate.

```sh
set -eu
umask 077
b=$(mktemp -d "$PWD/.ai/go114.XXXXXX")
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off
export CGO_ENABLED=0 GOENV=off GOFLAGS="" GOMAXPROCS=1
export GOROOT="$(go env GOROOT)"
(cd backends/go && go build -mod=readonly -trimpath -buildvcs=false \
  -ldflags="-s -w" -o "$b/go-evidence" .)
uv run --offline --no-sync --with tiktoken==0.14.0 python - "$b" <<'PY'
import json
import sys
from pathlib import Path
from research.navigation import go21, native21

folder = Path(sys.argv[1])
lock = Path("research/navigation/go114.json")
inputs = json.loads(lock.read_text())
pins = {name: inputs[name]["pin"] for name in ("lru", "fs", "human")}
go21.PROJECTS = native21.PROJECTS = pins
go21.LOCK = native21.LOCK = lock
go21.freeze(folder)
native21.run(folder, "provider")
PY
```

## Release boundary

The focused Python suite passed 35 tests with one existing AnyIO
warning. Go test and vet passed. The full suite, other hosts and
a fresh distribution build remain open. The local trimmed Go build
has SHA-256 `5db74f8d2f889b212327725d7f24d2f859f03800303c49012943c0e6977c756a`.
The [cycle 98 digest](NATIVE-0.9-98.md#installed-verification) belongs
to the older helper. Existing binaries require a rebuild. A trimmed
local build required the SDK root to be set explicitly on this host.

GitHub returned no push or pull request runs for `7e2f74c`.
The working candidate extends that commit. Keep the
[release checklist](NATIVE-0.9-112.md#remaining-release-work) open
for the actual revision. [Cycle 115](NATIVE-0.9-115.md)
verified delivery and closed a gap in the Go reference query.
