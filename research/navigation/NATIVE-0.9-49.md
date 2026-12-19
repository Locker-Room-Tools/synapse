# 0.9 cycle 49 · Python import evidence

**A local destination alone no longer admits a Python call.** The
[adapter](../../src/synapse/core/semantics/pyright.py) now checks the
intervening import bindings with Pyright. The installed server withheld
the [cycle 48 external call](NATIVE-0.9-48.md) and a new indirect
variant while serving the independent local call. The fixed path
scores held across five languages. The full idna batch lost two sites.

## Which signal identified the import

In a direct probe of Pyright 1.1.414, the call hierarchy, definition
and declaration at `pick()` all named the final local function.
Adding a contradictory external stub changed that function from
blue to green. Agreement among these endpoint answers still left
the intervening package invisible.

| Pyright request | Observed result | Use |
| --- | --- | --- |
| Document highlights at the call | Call and local alias token | Associate one call with its binding |
| Definition on the module token | Local source, external initializer, or both stub and initializer | Require one captured .py document |
| References at the alias in `import run as pick` | Alias and local uses | Insufficient to cross the import |
| References at the original name `run` | References in the exporting module, including the re-export | Check the next binding within the selected document |
| Definition on the bare dot in idna's `from . import` | Empty | Withhold the hop |

The syntax tree supplies UTF-16 coordinates for the module, imported
name and binding of top-level from-imports. Pyright supplies every
link. Starting with the highlighted uses, require one binding before
continuing to another document. Restrict references to the module
returned by Pyright. Stop at an exact match to the call hierarchy's
function declaration or reject the site. A same-file call also needs
the highlighted declaration. A cycle, unsupported syntax, multiple
bindings or missing evidence leaves the site unverified. No package
name search, filesystem import resolver or project interpreter runs
during discovery.

The producer runs in the background. The MCP request still reads one
published generation. The two public tools and structural index are
unchanged.

## Installed replay

The [driver](native49.py) reuses the trusted fixture and offline
interpreter setup from cycle 48. The common path at client.py:5
imports shared directly. The call at line 8 passes through an external
package. The call at line 12 imports a local alias from bridge.py.
The [baseline driver](native48.py) reproduced the wrong stub target
and stale answers after replacement and removal on the cycle 46 wheel.
The new fixture's client bytes stayed unchanged. CPython ran separate
trusted probes. The project interpreter was never used for selection.

| Active generation | Change | Common | Via external package | Via bridge |
| ---: | --- | --- | --- | --- |
| 1 | Local bridge re-exports blue as via | shared | Withheld | blue |
| 2 | Matching bridge.pyi | shared | Withheld | Withheld |
| 3 | Contradictory bridge.pyi | shared | Withheld | Withheld |
| 4 | Remove bridge.pyi | shared | Withheld | blue |
| 5 | Bridge re-exports the external package's pick | shared | Withheld | Withheld |
| 6 | Restore local bridge | shared | Withheld | blue |

The local runtime probe returned 11 for both stubs. The matching
stub is a deliberate coverage cost. The module check requires one
source document and makes no attempt to prove stub equivalence.
Each captured edit withdrew old paths before recovery. The structural
peer's common path remained byte-identical.

During generation 5 the driver added a matching external stub, replaced
it with a contradictory one, removed the stub, replaced the package
initializer and finally removed the package. The separate runtime
probe returned blue, blue, green and then a missing import. The
Pyright CLI dependency report confirmed the selected file on each
change. The CLI report is diagnostic only.

The active generation stayed unchanged throughout these external
edits. Neither blue nor green was reported for either dependent call.
Fresh sessions with each stub and the replacement also excluded both
targets. After removal, Pyright reported a missing import. A fresh
session returned unavailable on all 24 paired checks, including the
common path. Project errors still suppress a whole new batch.

**Keep the interpreter environment stable and restart after changes.**
The adjustment removes the observed false hops by withholding calls
that lack evidence. It does not monitor host packages, prove that all
possible imports were discovered or establish runtime behavior.

## Coverage and cost

| Prepared idna 3.18 | Cycle 46 wheel | Cycle 49 wheel |
| --- | ---: | ---: |
| Candidate sites | 175 | 175 |
| Bound direct calls | 56 | 54 |
| Unavailable sites | 119 | 121 |
| Bound labelled sites | 19/19 | 19/19 |
| Verified positive pairs | 14/14 | 14/14 |

The two withheld sites are cli.py:85:19 (decode) and cli.py:87:19
(encode). Pyright highlighted the imports at line 12 and selected
the implementations in core.py at 582 and 510. Its references also
included idna/__init__.py. The module query at the relative prefix
returned no definition. A reference in an initializer cannot by itself
establish which module supplied the binding.

An instrumented worktree run on idna counted 56 document highlights,
11 module definitions and 11 reference requests in addition to the
existing hierarchy and diagnostic work. These are internal language
server requests. There is no new MCP round trip. This cycle did not
benchmark latency or optimize repeated queries.

The [five-language replay](native34.py) preserved all 146 ordered
case rows, including ten exclusions, 131/136 verified pairs, 75/136
structural pairs and 215/221 labelled sites. Two summary differences
remain. The Python batch changed as shown above. The negative
codec.py:18 encode to core.py:582 decode search stopped hitting the
depth limit and still returned no path. Rust and C# retained their
two depth limits. None of these misses proves absence.

The [installed control](native33.py) passed eight fixture generations
and the cold idna path. The [method control](native35.py) retained four
runtime witnesses and three fixture generations. Earlier attempts
during heavy host load failed a startup handshake and timed out during
initial diagnostics. A separate Pyright version probe took 4.8 seconds
against a two-second startup budget. Replays passed with the original
limits. The cause of each individual timeout was not isolated.

Ruff, formatting and strict mypy passed. The focused suites passed
198 tests. The full tests and research/navigation run passed 3,254
tests with 20 skips and one AnyIO pytest deprecation warning.

## Reproduction

Use the [cycle 48 prerequisites](NATIVE-0.9-48.md#reproduction) and
the cycle 46 Roslyn helper. The local wheel still carries version
0.8.0. Use the rebuilt wheel below. The run used Python 3.14.4 on
macOS and the pinned Pyright 1.1.414 package. Run only on trusted
inputs. The baseline driver intentionally reproduces the old behavior
using its own pinned wheel.

```sh
umask 077
b="$PWD/.ai/cycle49"
mkdir -p "$b"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
export NODE_COMPILE_CACHE="$b/node-cache"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
py="$b/venv/bin/python"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
replay_cycle() {
  module="research.navigation.native$1"
  shift
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m "$module" "$@"
}
replay_cycle 48 "$PWD/.ai"
replay_cycle 49 "$PWD/.ai"
replay_cycle 35 "$PWD/.ai" "$py"
replay_cycle 33 "$py" "$(command -v node)" "$PWD/.ai/cycle32/tools/node_modules/pyright" \
  "$PWD/.ai/cycle33/real/idna"
replay_cycle 34 "$PWD/.ai" "$py" "$PWD/.ai/cycle46/csharp/out/bin/RoslynProject/release"
.venv/bin/python -m pytest -q tests research/navigation
```

[Cycle 50](../NEXT.md#09-cycle-50--python-package-evidence) will
check whether the analyzer can establish the missing package link.
