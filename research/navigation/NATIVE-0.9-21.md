# 0.9 cycle 21 · Go path replay

The internal Go provider verified all 1,122 positive pairs across three
pinned modules. The release verified 773. Of the 349 additional routes,
330 started under `websocket/examples/`. Keep the provider explicitly
activated. These results support the architecture and do not establish
a general token saving or justify a new response hint.

## Fixed controls

The [input lock](go21.json) records the checker hash, Go environment,
module versions, tree digests, selected files, label digests and case
order before either replay. The chi snapshot was unavailable locally.
The [label driver](go21.py) uses `go list -deps -export` and the existing
[go/types checker](../engine/graph48.go) on non-test builds. It checks
the main packages from source and imports external compiler exports.
It never reads Synapse relations or output from the Go helper. The
checker and provider share Go's type system, so this tests integration
and static evidence. Runtime dispatch is outside the reference graph.

Use [cycle 52 ordering](flows52.py) with no sample limit. Take every
ordered pair on different files whose shortest static path contains
two or three calls. Omit closure bodies and calls without a named owner.
Then take up to eight distinct lexicographically ordered negative pairs
per category per module, in order of interface, external and method.
Each caller has a use of the same name as a locally called declaration
that is unreachable from it at any depth in the reference graph.

| Module | Positive pairs | v0.8.0 verified | Go verified | Negative controls |
| --- | ---: | ---: | ---: | ---: |
| google/uuid v1.6.0 | 41 | 35 | 41 | 0 |
| spf13/pflag v1.0.9 | 663 | 663 | 663 | 13 |
| gorilla/websocket v1.5.3 | 418 | 75 | 418 | 18 |
| Total | 1,122 | 773 | 1,122 | 31 |

## Where paths changed

The [replay](native21.py) indexes each module separately per arm.
It requests both names together and retries a missing handle with its
file scope. All endpoints were indexed and retrieved. Two positives and
two controls needed one retry each per arm. The same pairs were therefore
available to the known-handle diagnostic and the retrieval workflow.

Check every hop by owner and target declaration offsets, invocation
file, physical line and byte column. The release omits the column on
the wire. All matching indexed exact or scoped invocation sites on the
line must agree with the reference. The provider reports a column and
must also bind to the indexed site under the active generation.

- Both arms returned no paths on all 31 controls (3 interface, 13
  external, 15 unrelated methods). This checks a small selected set.
- All 1,983 returned release hops and 2,873 provider hops passed,
  counting repeated sites across routes. No returned path required
  discarding an unsupported inference.
- All 349 release misses lacked a route even with unbounded traversal of
  the stored call graph. Across all active reference sites the release
  matched 48/52 in uuid, 602/602 in pflag and 142/207 in websocket.
  The provider emitted and bound all 861 sites with no binding gaps.
  No positive failed on retrieval, binding or traversal limits.
  Release indexing also covers files outside the selected build, so
  surplus stored edges alone cannot measure wrong targets.
- A post hoc split removes all 330 example-origin pairs. The release
  then verified 773/792 and the provider 792/792. The remaining gains
  were six routes in uuid and thirteen in websocket. Many pairs share
  callers and hops. They are dependent observations.

## Cost of a missed path

Count positive-case core JSON replies with `o200k_base`. Include scope
retries. Replace the validated random generation ID with the first 32
hex characters of the module label digest for token counting. Each
fallback policy requests both endpoints once, only on a path miss.
Count the two policies separately.

| Workflow | Orient | Path | Fallback | Total tokens | Calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| v0.8.0 stop on miss | 534,988 | 246,821 | 0 | 781,809 | 2,246 |
| v0.8.0 default fallback | 534,988 | 246,821 | 481,832 | 1,263,641 | 2,595 |
| v0.8.0 compact fallback | 534,988 | 246,821 | 437,914 | 1,219,723 | 2,595 |
| Internal Go provider | 534,988 | 364,009 | 0 | 898,997 | 2,246 |

Both fallback modes showed matching physical source from both endpoints
on 349/349 misses. In the same 345 cases the caller excerpt contained a
line with a first call on a reference route. The four remaining cases
shared a caller in `examples/command/main.go`. Neither policy earns path
credit from endpoint excerpts. All 349 remain unresolved in this score.
Compact saved 43,918 fallback tokens (9.1%).

The provider cost 15.0% more than stopping after a release miss and
26.3% less than applying compact after each miss. Outside examples the
provider cost **664,782** tokens against **653,151** with release compact
fallback (+1.8%). These are fixed reply costs. They exclude requests,
instructions, schemas, model turns, indexing and provider execution.
No agent chose a strategy here. Keep task-level savings and recovery
hints open for held-out free-start tasks.

## Reproduction

Use an empty private output directory, the worktree environment with
the Go grammar, Go 1.26.2 on macOS arm64, cached modules including
[helper dependencies](../../backends/go/go.mod), cached tiktoken 0.14.0
and its cached `o200k_base` encoding. Keep assertions enabled.

```sh
set -eu
umask 077
b="$PWD/.ai/cycle21"
mkdir -p "$b/tag"
export GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GONOPROXY=none GOVCS='*:off'
export GOWORK=off GOENV=off GOPACKAGESDRIVER=off CGO_ENABLED=0 GOFLAGS=
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0
export PYTHONHASHSEED=0
test "$(git rev-parse 'v0.8.0^{}')" = 99a123c2e5140d0a485561ecb0b9ba2f325f803b
git archive v0.8.0 src | tar -xf - -C "$b/tag"
.venv/bin/python -m research.navigation.go21 "$b"
(cd backends/go && go build -mod=readonly -o "$b/go-evidence" .)
PYTHONPATH="$b/tag/src:$PWD" SYNAPSE_DATA_DIR="$b/data-tag" \
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native21 "$b" tag
PYTHONPATH="$PWD" SYNAPSE_DATA_DIR="$b/data-provider" \
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native21 "$b" provider
.venv/bin/python -m research.navigation.native21 "$b" summary
.venv/bin/python -m pytest -q research/navigation/test_native21.py
```

Two complete runs produced byte-identical result files for all six
module and arm combinations after generation normalization.
The [Go dependency](NATIVE-0.9-20.md), [Rust refresh](NATIVE-0.9-16.md),
[Roslyn point](NATIVE-0.9-17.md) and [Roslyn project](NATIVE-0.9-18.md)
controls passed again. Keep the two public tools unchanged. The next
architecture check concerns C# project inputs outside the current inventory.
