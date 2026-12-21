# 0.9 cycle 42 · Installed TypeScript discovery trial

A fresh development wheel and the updated external helper verified
local paths in the materialized TypeScript dependency tree. The
[stdio replay](native42.py) covered six generations, two sizes of
the independent bundler project and shutdown with a blocked child.
The project still declares version 0.8.0. These results belong to
this worktree build and do not apply to the released wheel.

## Selection

The [selector](../../src/synapse/core/watch/project.py) requires the
existing exact host grant and external tools. On POSIX it checks the
sizes of the inputs the whole-tree selector would capture. Only
projects above 8 MiB can enter selective discovery. A bounded scan
counts up to 2,048 file and directory names, skipping .git contents.
If the name cap is exceeded, only the previous whole-tree path is
eligible, preserving small captures with unrelated entries.

The [standalone helper](../../backends/typescript/calls.cjs) keeps
the existing small-project handshake. The new path checks
`--discover-info` for `synapse-typescript/discover/1 6.0.3` before
starting a worker. Missing or older helpers, absent or mismatched
grants, missing package boundaries, nested projects and linked
inputs all left the trial server structural. The default profile
still exposed exactly orient and inspect in every session.

## Lifecycle

The [workspace](../../src/synapse/core/watch/typescript.py) supplies
file and directory names to the compiler, including empty directories.
The [adapter](../../src/synapse/core/semantics/typescript.py) answers
one content request at a time. It bounds selected content and the
returned call payload separately at 8 MiB. The root package boundary
is retained even if the compiler stops at a nearer package. The
compiler sees only supplied project content and pinned libraries.
It does not emit code, install dependencies or run project scripts.

The [cycle 41](NATIVE-0.9-41.md) comparison compiled several times.
The installed path obtains selection and calls together in one worker
invocation. It uses the common response decoder and index binding.
The monitor schedules work outside the request. Before publication
and on reuse it compares membership and rechecks the selected files
using descriptor-relative opens, identity, metadata and bytes.
Membership changes or selected input changes discard the old job.
An in-flight job also checks for changes to file metadata across
the inventory. A stale query withdraws evidence without starting Node.

A transient launch, transport or process error gets one retry after
250 ms. Each exchange has a 30-second timeout. Invalid input and
compiler rejection wait for a change. After retry exhaustion an
unchanged failed job also stays unavailable. Shutdown cancels active
work and reaps the process group. The stdio test replaced the helper
in its temporary tool directory with one that reported the expected
capability and then waited for 60 seconds. Closing the session removed
the child within the test's ten-second deadline.

## Results

The larger root contains the [materialized dependencies](NATIVE-0.9-40.md)
and an alternate declaration. The external compiler is independent
of the copy inside the project. Offline tsc confirmed the selected
declaration family for every published generation. The installed
server verified entry → total at line 2 throughout.

| Generation | Change | Selected declaration |
| ---: | --- | --- |
| 1 | Original CommonJS package | sourcemap-codec.d.cts |
| 2 | Redirect to invalid UTF-8, then repair | alternate.d.cts |
| 3 | Incompatible return type (TS2345), then repair | alternate.d.cts |
| 4 | Restore the original export | sourcemap-codec.d.cts |
| 5 | Change the root package to module type | sourcemap-codec.d.mts |
| 6 | Add a nested tsconfig.json, then remove it | sourcemap-codec.d.mts |

Invalid bytes in the unused alternate declaration preserved generation
1. Redirecting the export to that declaration immediately withheld
the route. During each persistent failure the verified session returned
unavailable with no hops or source. A separate structural session
continued to find the indexed path. The independent bundler project
verified render → sum → twice across three files both before and after
adding the full dependency tree. Offline tsc selected the same three
files for both layouts.

The [lifecycle tests](../../tests/core/watch/test_typescript.py)
exercise supersession without file notifications, replacement during
a read, link substitution, bounded retries, same-name repair and
cancellation of a waiting process. The [small installed control](native38.py)
retained eleven generations. The external helper is still provisioned
separately by the host.

## Limits

This rollout targets trusted POSIX roots. Real npm layouts with
linked binaries or more than 2,048 entries can still be ineligible.
Selection happens at startup. A small project growing beyond its cap
during a session needs a restart to enter selective discovery.
The monitor still scans names and reads selected bytes under its lock.
Individual checks do not constitute an atomic filesystem snapshot.
No latency, CPU or cross-platform improvement is claimed.

## Reproduction

Use the [cycle 41 offline environment](NATIVE-0.9-41.md#controls-and-reproduction)
with Node 26.13.0, TypeScript 6.0.3, the cycle 31 local modules and
the cycle 36 Roslyn helper. The two control links let the historical
cycle 38 runner use the fresh wheel without changing earlier artifacts.

```sh
umask 077
b="$PWD/.ai/cycle42"
mkdir -p "$b/controls/cycle38"
export SYNAPSE_DATA_DIR="$b/data" CARGO_TARGET_DIR="$b/target"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
py="$b/venv/bin/python"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
test -e "$b/controls/cycle31" || ln -s "$PWD/.ai/cycle31" "$b/controls/cycle31"
test -e "$b/controls/cycle38/venv" || ln -s "$b/venv" "$b/controls/cycle38/venv"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native42 "$PWD/.ai"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native38 "$b/controls"
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
  "$PWD/.ai" "$py" "$PWD/.ai/cycle36/csharp/out/bin/RoslynProject/release"
```

The [five-language comparison](NATIVE-0.9-36.md#fixed-comparison)
matched all 146 cases, three limits and ten batch and site summaries
from cycle 41. Verified pairs stayed at 131/136 and structural pairs
at 75/136. Ruff, strict mypy and the Node syntax check passed. The
full tests and research/navigation run passed 3,241 tests with 20
skips and one AnyIO pytest deprecation warning.

[Cycle 43](../NEXT.md#09-cycle-43--rust-call-sites-in-matchit) returns
to the six unmatched Rust call sites in the fixed comparison.
