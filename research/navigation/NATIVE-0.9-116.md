# 0.9 cycle 116 · Go index upgrade

**A successful first lookup hid a stale writer.** With the
[cycle 115 wheel](NATIVE-0.9-115.md), the first request using old
handles found `One → Single`. Changing the argument of a different
call in the same file made that path disappear. The shared process
had accepted a new session using its old Go query. The database still
advertised the new reference fingerprint.

## Reproduction and fix

The [installed replay](native116.py) kept the cycle 114 helper fixed.
On macOS arm64 both installations reported Python package version
0.9.0. The seed used the [cycle 112 wheel](NATIVE-0.9-112.md).
It found `Two → Make` and reported `unindexed-site` for both
`One → Single` and `Argument → Identity`. Each arm had its own data
root. Within an upgrade the two servers shared the same files,
database, configuration and managed helper.

With the previous candidate a stopped host passed. With a live
host the PID and installation path stayed the same across repair,
even though the session token changed. After editing
`Identity[int](1)` to `Identity[int](22)`, the database contained
17 symbols and 16 relations. A clean run had the same symbols and
20 relations. Both neutral sites on lines 4 and 8 were missing.

[Shared registration](../../src/synapse/core/watch/shared.py) now
compares the extraction fingerprint. It covers the writer contract,
schema, extractor and queries. The stop request still targets the
observed root, PID and session. [Writer 44](../../src/synapse/core/index/contract.py)
also invalidates existing indexes that could carry a misleadingly
current fingerprint. The schema remains at 8. The [regression test](../../tests/core/watch/test_shared.py)
changes just the query inventory. It failed before the fix.

## Installed results

| Starting state | First verified request | After the edit |
| --- | --- | --- |
| Clean workspace | All four positive paths found | Same four paths |
| Old process stopped | Old handles found `One → Single` | Matched clean run |
| Old process live | New writer found `One → Single` | Matched clean run |
| Another project using the old host | Startup refused until that session stopped | Matched clean run after restart |

For the last row, the CLI reported incompatible shared settings
before MCP initialization. The second project retained its original
session. The replay explicitly stopped that session and restarted
the server. The first call then used the original handles. This
case requires coordination across projects.

The comparison includes every symbol and relation row ordered by ID,
the reference fingerprint, the edited file hash and 12 named handles.
The driver waits for the watch write on disk before asking for source.
The same session served the edit and the backend generation changed.
The trusted paths included the correct source windows. Dynamic calls
and conversions remained unproven, the excluded endpoint stayed
outside the build and untrusted navigation retained structural scope.
The default profile exposed only orient and inspect.

## Open reader

A separate check reused the exact database left by the failed live
upgrade. The diagnostic script read the old handles through a read-only
SQLite connection. Exiting a Python SQLite context manager ended the
transaction but left the connection open. The first request reported
`database is locked` after 120 seconds of waiting for a competing
repair. No second rebuild was launched in the experiment.

After closing the diagnostic connection before launching the server,
the first inspect found the path. All 17 symbols and 20 relations
matched the clean post-edit run. No project file, index or watch
metadata was removed by the driver. This demonstrates recovery
of an already affected workspace. It does not establish how often
ordinary users hold a connection during repair.

To isolate this case, keep a read-only connection to the stale index
open across the first inspect in the stopped arm. Repeat from the
same stale index with the connection closed. [Cycle 117](NATIVE-0.9-117.md)
checked shorter holds and genuine concurrent rebuilds.

## Replay

Follow the [binary host preparation](NATIVE-0.9-98.md#reproduction)
with the candidate wheel, the [updated helper](NATIVE-0.9-115.md#candidate-and-release-checks)
and no source archive. Before preparing the inventory put the seed
wheel alone in `$root/inputs/previous`. Copy the following modules
into the host after preparation and use a new host label per run.

```sh
mkdir -p "$root/research/navigation"
for name in host57 host60 host84 host85 slots86 native91 native93 native94 native98 native115; do
  cp "research/navigation/$name.py" "$root/research/navigation/"
done
sh research/navigation/host91.sh "$root" upgrade native116
.venv/bin/python -I research/navigation/pack91.py check "$root"
```

[The launcher](host91.sh) installs the two wheels in separate
environments with the same offline dependencies. It blocks outbound
IP and access to the checkout. The driver requires assertions.
This checks a change of installation with a retained workspace.
It does not replace a running plugin environment in place.

## Candidate

| Wheel | SHA-256 |
| --- | --- |
| Seed | `20d36818c97c7a619cf6664425e4c1a77aa879f4325b14b19841a4a5a14648cf` |
| Failing candidate | `6c4b773ea392c35f6b58c57ea3845f68743fb4d244223425368e0f980bbeb01c` |
| Writer 44 | `e984f371e4a4da96b076ef56393cc1dcb6f46f5c993457ab238c74cccc064483` |

The isolated build set the Python version to 0.9.0. Only
`core/index/contract.py`, `core/watch/shared.py` and RECORD changed
in the wheel relative to cycle 115. The source archive, wheel RECORD
and 0.9.5 plugin pins were checked against the candidate. The local
suite covering index, watch, lifecycle, concurrent rebuilds, Go,
backend paths and plugin packaging passed 660 tests with one skip
and the existing AnyIO warning. Ruff and strict mypy passed.

GitHub returned no push or pull request runs for `7e2f74c`. The
working changes are unpublished. The [remaining release checks](NATIVE-0.9-112.md#remaining-release-work)
still require the full candidate on Ubuntu and Windows. No live
agent profile, model or marketplace was used.
