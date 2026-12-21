# 0.9 cycle 80 · C# refresh coalescing

**Keep the current default.** Delaying retries cut Roslyn helper
launches from 73 to 27 per layout across the eleven phases. After
the longest burst the first correct path took an extra 446 ms in
the single project and 298 ms in the nested project. Both monitors
returned the correct overload after writes stopped. Check the balance
on [Serilog in cycle 81](NATIVE-0.9-81.md).

## Experiment

The [patch](coalesce80.patch) applies only to disposable installs.
The first job starts as usual. If a changed input cancels an unpublished
Roslyn job, the monitor withdraws it immediately and waits for 350 ms
of observed stability before retrying. It compares full snapshots
without their per-sweep generation IDs. The deadline stays fixed at
two seconds from cancellation. The monitor continues checking inputs
and waits outside the lock. Project selection, directory membership,
publication checks and both MCP tools are unchanged.

The [driver](native79.py) ran the [cycle 79 phases](NATIVE-0.9-79.md)
in the same order. It then toggled an unrelated name in alternating
pairs under `bin` and `obj` for 32 steps, with a sample and 200 ms
between steps. On step nine it also created `bin/Choice.flag`,
changing the expected result from 22 to 11. A separate offline
build and execution supplied the reference. Each layout ran once
per policy, current first. The nested project used the same
[experimental selector](nested76.patch) in both arms.

## Work per layout

Counts were identical across layouts. Each pair shows current → delayed.
The [observer](host79.py) counts scheduled jobs and subprocess launches
separately. Each job launched one `--describe` in these phases. Cancelled
means withdrawn before publication. Startup, the helper probe and
the separate shutdown check are excluded.

| Phase | Jobs / descriptions | Cancelled | Call exports | Published |
| --- | ---: | ---: | ---: | ---: |
| Quiet and unchanged Build | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| Rebuild | 3 → 2 | 2 → 1 | 1 → 1 | 1 → 1 |
| 12 writes with reads | 12 → 3 | 11 → 2 | 1 → 1 | 1 → 1 |
| 12 writes without reads | 12 → 3 | 11 → 2 | 1 → 1 | 1 → 1 |
| Four flag changes | 4 → 4 | 0 → 0 | 4 → 4 | 4 → 4 |
| Caller edit | 1 → 1 | 0 → 0 | 1 → 1 | 1 → 1 |
| Sustained writes | 32 → 5 | 31 → 4 | 1 → 1 | 1 → 1 |
| Total | 64 → 18 | 55 → 9 | 9 → 9 | 9 → 9 |

No job failed. Both policies started work during the silent burst.
The reduction came entirely from fewer description launches. The
experiment did not measure CPU time or memory.

## First verified path after each phase

Elapsed milliseconds include polling and the source and path requests.
For bursts, timing starts after the last iteration, including its
sample where applicable. These are individual observations.

| Phase | Single current | Single delayed | Nested current | Nested delayed |
| --- | ---: | ---: | ---: | ---: |
| Rebuild | 2578 | 2739 | 2744 | 3082 |
| 12 writes with reads | 2563 | 2745 | 2806 | 3113 |
| 12 writes without reads | 2539 | 2846 | 2802 | 3107 |
| Create bin flag | 2674 | 2390 | 2733 | 2831 |
| Remove bin flag | 2561 | 2398 | 2737 | 2826 |
| Create obj flag | 2582 | 2457 | 2825 | 2735 |
| Remove obj flag | 2466 | 2462 | 2814 | 2917 |
| Caller edit | 2425 | 2514 | 2727 | 2863 |
| Sustained writes | 2392 | 2838 | 2798 | 3096 |

All 32 samples during each sustained burst had readable source and
a gap in the verified path. No sample exposed the wrong destination.
Stale or unavailable responses carried no generation, nodes, hops or
excerpt. Both flag locations switched the selected overload on creation
and removal. The edit exposed the updated caller while the path was
unavailable. The driver checked both destinations, the call site and
the excerpt, then verified the recovered generation again after 450 ms.
Restore assets remained byte-identical.

## Deadline and shutdown

The longest observed cancellation-to-scheduling intervals were 2011 ms
and 2013 ms respectively, including monitor and input checks. During
Rebuild they were 354 and 355 ms. The timer bounds the intentional
delay. A slow check or a busy worker can postpone execution, and
continuous changes can still prevent publication. A separate clock
check verified immediate first attempts, no delay after withdrawing
a published batch or cancelling another provider, stability across
generation changes and a fixed deadline across input changes.

For shutdown the driver created an output file, waited for a description
launch, removed it, observed cancellation and checked that the path
was unavailable. Both delayed sessions closed before another job was
scheduled (246 and 205 ms). Both current sessions scheduled and
cancelled one more job (268 and 210 ms). All four exited without a
late publication.

## Reproduction

Use the [cycle 78 wheel and installs](NATIVE-0.9-78.md#controls-and-reproduction)
and cycle 75 helper on macOS arm64 with Python 3.14.4 and .NET SDK
11.0.100. Run only on trusted fixtures with assertions enabled.
The driver executes MSBuild and the comparison program.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/cycle80.XXXXXX")
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  old="$PWD/.ai/cycle75"
  wheel="$PWD/.ai/cycle78"
  replay_cycle() {
    uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native79 "$old" "$@" --extended
  }
  for slot in single nested; do
    uv venv --offline --python .venv/bin/python "$b/$slot"
    py="$b/$slot/bin/python"
    uv pip install --offline --python "$py" "$wheel"/dist/*.whl watchfiles > "$b/$slot-install.log" 2>&1
    pkg=$("$py" -I -c 'from pathlib import Path; import synapse; print(Path(synapse.__file__).parent)')
    if [ "$slot" = nested ]; then
      patch -p1 -d "$pkg" < research/navigation/nested76.patch
    fi
    patch -p1 -d "$pkg" < research/navigation/coalesce80.patch
  done
  replay_cycle "$wheel" > "$b/base.log" 2>&1
  replay_cycle "$wheel" --nested > "$b/base-nested.log" 2>&1
  replay_cycle "$b" > "$b/candidate.log" 2>&1
  replay_cycle "$b" --nested > "$b/candidate-nested.log" 2>&1
  grep -hE '^(phase|shutdown) ' "$b"/base*.log "$b"/candidate*.log
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_roslyn.py tests/core/navigation/test_backend_path.py tests/core/navigation/test_call_path.py
```

The focused tests passed 106 cases on each policy. The worktree run
reported one AnyIO pytest deprecation warning. Ruff and strict mypy
passed on the worktree source, tests, both drivers and the patched
monitor.
