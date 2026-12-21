# 0.9 cycle 79 · C# refresh during builds

**Keep both output directories in the C# snapshot.** Flags in either
`bin` or `obj` changed the overload executed by the independent build.
Unrelated output writes also cancelled repeated analyses. Each burst
of twelve changes produced eleven cancellations and one publication,
including when the client sent no requests during the writes.

## Installed replay

The [driver](native79.py) used the [cycle 78 installations](NATIVE-0.9-78.md#controls-and-reproduction)
in order, first the single root SDK project and then the disposable
[nested selector](nested76.patch) with a referenced library. All source
and project files were temporary. The driver restored from local
sources, warmed the output folders with an offline build and opened
one trusted stdio session per layout. Only orient and inspect were
available. No production code, project selection or MCP contract changed.

The [observer](host79.py) logged the installed monitor's state
assignments and Python subprocess launches outside the checkout.
A scheduled generation ends in publication, cancellation if superseded
before publication, or failure if withdrawn with an error. Cancellation
counts describe jobs, including queued work. They do not measure OS
process termination. Counts exclude startup and the initial tool probe.
The driver ran all builds separately from MCP. The monitor launched
Roslyn on background threads.

The following counts were identical in both layouts in the final
sequential replay. Each row is per layout. Each flag transition is
one creation or removal.

| Phase | Jobs | Roslyn descriptions | Call exports | Cancelled | Published |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ten quiet samples | 0 | 0 | 0 | 0 | 0 |
| Build without edits | 0 | 0 | 0 | 0 | 0 |
| Rebuild | 2 | 2 | 1 | 1 | 1 |
| Output burst with reads | 12 | 12 | 1 | 11 | 1 |
| Output burst without reads | 12 | 12 | 1 | 11 | 1 |
| Four flag transitions combined | 4 | 4 | 4 | 0 | 4 |
| Caller edit | 1 | 1 | 1 | 0 | 1 |

A burst alternated six creates and six removals of `unrelated.tmp`,
switching between bin and obj after each pair. The driver waited
250 ms before the next write, plus one source and two path requests
in the reading arm. In the silent arm it verified that a description
had started before sending the first request after the writes.

## Availability and recovery

All ten quiet samples and all seven samples during the unchanged
build in each layout returned the expected path. During Rebuild the
single project had five hits and three gaps, the nested project four
hits and five gaps. During the burst with reads, all twelve samples
per layout had source but no current verified path. No sampled reply
reported a wrong destination. Unavailable or stale results had no
generation, route or source excerpt.

| First correct path after the phase, ms | Single project | Nested project |
| --- | ---: | ---: |
| Rebuild | 2,482 | 2,818 |
| Output burst with reads | 2,548 | 2,811 |
| Output burst without reads | 2,543 | 2,882 |
| Caller edit | 2,630 | 2,817 |

The timer starts when the driver finishes the phase. The burst with
reads includes a sample after the last write before timing starts.
The driver sampled at 60 ms intervals plus request time during recovery
and rechecked the same generation 450 ms later. These are individual
observations. An earlier run saw one description for Rebuild in the
single project and three in the nested project, so scheduling counts
can vary. Neither run establishes a latency bound.

## Why the directories matter

The tracked targets file enabled `Extra.cs` when either
`Exists('bin/Choice.flag')` or `Exists('obj/Choice.flag')` was true.
The driver created and removed each flag separately beside the
compiling project, under the referenced library for the nested case.
An independent copy outside the watched tree was rebuilt and executed
for every transition. MSBuild Compile items and console output had to
agree. Adding the flag selected `Pick(int)` and printed 11. Removing
it restored `Pick(long)` and printed 22.

All eight transitions across the two layouts passed. Each required
a new generation, the right handles, file, line, byte column and
caller excerpt at `Entry.Start`. The unselected destination had to
be excluded or have no path as appropriate. The final caller edit
added `+ 0` and the updated text was readable while the path was
unavailable. Restore assets stayed byte-identical.

The [monitor](../../src/synapse/core/watch/semantic.py) withdraws a
changed snapshot and can schedule another job on its next check.
The repeated cancellations warrant a scheduling experiment.
[Cycle 80](NATIVE-0.9-80.md) tested
a bounded delay after cancellation while retaining immediate withdrawal,
structural source access and full directory coverage.

## Reproduction

Use macOS arm64, Python 3.14.4, .NET SDK 11.0.100 and the existing
cycle 75 helper and cycle 78 environments. Only run on trusted fixtures.
Keep assertions enabled. The script runs MSBuild and the comparison
application.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle79.XXXXXX")
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  old="$PWD/.ai/cycle75"
  wheel="$PWD/.ai/cycle78"
  replay_cycle() {
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native79 "$old" "$wheel" "$@"
  }
  replay_cycle > "$b/observed.log" 2>&1
  replay_cycle --nested > "$b/observed-nested.log" 2>&1
  grep "^phase " "$b/observed.log" "$b/observed-nested.log"
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_roslyn.py tests/core/navigation/test_backend_path.py tests/core/navigation/test_call_path.py
```

The focused selection, semantic watch, Roslyn and path suites passed
106 tests with one AnyIO pytest deprecation warning. Ruff and strict
mypy passed on source, tests and both new research scripts.
