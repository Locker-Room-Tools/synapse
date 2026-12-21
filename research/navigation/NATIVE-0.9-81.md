# 0.9 cycle 81 · C# refresh on Serilog

**Keep immediate retries.** Across three pairs, waiting after
cancellation saved two of 26 helper launches, both during Rebuild.
On overlapping saves it saved none and the median time from the
final save to the correct path rose from 3803 to 4157 ms. Keep the
[burst experiment](NATIVE-0.9-80.md) available for sustained writes.
[Cycle 82](NATIVE-0.9-82.md) returned to installation and upgrades.

## What changed during the replay

The [driver](native81.py) used [Serilog 4.2.0](NATIVE-0.9-46.md)
with a single restored net9.0 target. It ran three sequential pairs,
current then [delayed](coalesce80.patch), each in a fresh copy with
its own data directory and trusted installed stdio session. Both arms
used automatic project selection, native events and the two default
tools. The [observer](host79.py) recorded monitor transitions and
Roslyn subprocess launches. Counts exclude startup and warm-up.

After a warm build and a verified path, the driver ran an unchanged
Build and a Rebuild with `--no-restore` outside the server. It sampled
caller source and paths while each command ran. It then edited the
call on line 75 of `Events/LogEventProperty.cs` in `EnsureValidName`.
An isolated save selected a different predicate. Two successive
saves selected a third method and restored the original expression.
The driver waited for the first description launch and checked that
no call export or publication had occurred before the second save.

A separate copy compiled all three variants and used an explicit
[Roslyn export](native47.py) for each. The same helper supplied the
reference and server results. This checks refresh against a fresh
compilation, without independently validating Roslyn itself.

| Variant | Target | Declaration line | Call byte column |
| --- | --- | ---: | ---: |
| Initial and final | LogEventProperty.IsValidName | 67 | 14 |
| Isolated save | KeyValuePairSettings.IsValidSwitchName | 159 | 66 |
| Superseded save | SettingValueConversions.TryParseStaticMemberAccessor | 137 | 69 |

Each sample requested all three destinations. A found path had to
match both handles, the direct backend hop, file, line, byte column
and expression in the excerpt. A stale or unavailable response could
carry no generation, nodes, hops or excerpt. After each save the
driver checked the gap before and after reading the updated caller.
It required a new generation for each completed edit phase, checked
it again after 450 ms and verified unchanged restore assets.

## Results

All six sessions recovered. No sample returned a wrong destination
or exposed the superseded path. Every scheduled job launched one
description. A cancellation means the monitor withdrew an unpublished
job. Counts below sum the three runs per policy, current → delayed.

| Phase | Descriptions | Call exports | Cancelled | Published |
| --- | ---: | ---: | ---: | ---: |
| Unchanged Build | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| Rebuild | 8 → 6 | 3 → 3 | 5 → 3 | 3 → 3 |
| Isolated save | 3 → 3 | 3 → 3 | 0 → 0 | 3 → 3 |
| Overlapping saves | 6 → 6 | 3 → 3 | 3 → 3 | 3 → 3 |
| Total | 17 → 15 | 9 → 9 | 8 → 6 | 9 → 9 |

The following times in milliseconds include MCP requests and polling.
For builds, timing starts when the driver observes build completion.
For edits, it starts at atomic replacement. A path sample ends after
checking all three destinations. Each cell lists trials in order.

| First correct path | Current | Delayed | Medians |
| --- | ---: | ---: | ---: |
| Unchanged Build | 48, 46, 50 | 52, 46, 48 | 48 → 48 |
| Rebuild | 3634, 4741, 3598 | 3956, 3993, 4912 | 3634 → 3993 |
| Isolated save | 3678, 4106, 3794 | 3671, 3803, 3640 | 3794 → 3671 |
| Final save | 3803, 3886, 3716 | 4028, 4405, 4157 | 3803 → 4157 |

| Caller source or save interval | Current | Delayed |
| --- | ---: | ---: |
| Isolated save | 190, 192, 182 | 153, 164, 152 |
| Superseded save | 84, 87, 123 | 84, 116, 82 |
| Final save | 82, 79, 84 | 110, 76, 79 |
| Between saves | 92, 94, 130 | 90, 123, 88 |

All 18 source checks after saves saw the new expression within 192 ms,
including the first path sample. The final path took 225, 519 and
441 ms longer with the delay. The measured cancellation-to-scheduling
intervals for those saves were 376, 371 and 358 ms. No delay applied
to isolated edits. Rebuild timings varied in both directions. Three
pairs on one prepared library cannot establish a general latency or
resource saving.

## Reproduction

Use macOS arm64, Python 3.14.4, .NET SDK 11.0.100 and the local
[Serilog checkout](NATIVE-0.9-46.md) under
`.ai/cycle05/roots/serilog-4.2.0`. Reuse the cycle 75 Roslyn helper
and the single-project installs from [cycle 80](NATIVE-0.9-80.md#reproduction).
All 117 Python modules in the cycle 78 development wheel matched the
worktree and current installation. The delayed copy differed only in
`core/watch/semantic.py`. Run with assertions enabled on trusted
fixtures. The replay runs local MSBuild and compiler tools.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/serilog81.XXXXXX")
  export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
  export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native81 "$PWD/.ai" > "$b/paired.log" 2>&1
  grep -E '^(reference|policy|phase|source|save interval)' "$b/paired.log"
)
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_roslyn.py tests/core/navigation/test_backend_path.py tests/core/navigation/test_call_path.py
```

The 106 focused tests passed with one AnyIO pytest deprecation warning.
Ruff and strict mypy passed on the driver, production source and tests.
