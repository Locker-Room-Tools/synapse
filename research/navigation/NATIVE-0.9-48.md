# 0.9 cycle 48 · Python environment selection

**Keep the installed Python selector narrow.** Two local function
handles can depend on an external package between them. The installed
server retained the old target after package replacement and removal.
A fresh server picked up those changes. In a separate control, an
inconsistent type stub led even a fresh server to a different local
function from the one CPython called.

## What selected the interpreter

The [selector](../../src/synapse/core/watch/project.py) uses the MCP
server's `sys.executable` as its build identity. The
[adapter](../../src/synapse/core/semantics/pyright.py) passes that path
to Pyright as `python.pythonPath`. It removes PYTHONPATH, PYTHONHOME and
VIRTUAL_ENV from the worker environment, disables user site packages
and stages the captured project bytes in a temporary directory.

The [replay](native48.py) installed the same development wheel into two
disposable external environments. Each contained a typed fixture package
called `synapse48_choice`. Its initializer exported a local function as
`pick`. Only the chosen function differed between environments. The
project contained client.py, synapse48_local.py and pyrightconfig.json.
Their bytes stayed identical through the package experiments.

The independent CPython probe ran the trusted fixture with `-I -B`
and explicitly added the project directory. It checked the imported
package filename, selected function name and both results. A separate
Pyright 1.1.414 CLI probe used the corresponding interpreter and
`--verbose --dependencies`. Both runs listed the project ahead of the
host's site-packages, with bundled typeshed, the local typings path
and host standard library also in the search inventory. The dependency
report identified the package file imported by client.py. These are CLI
observations. The installed language server was checked separately
through its selected handles and physical call sites.

## One project, two hosts

Two trusted stdio clients ran concurrently with VIRTUAL_ENV pointing
to Green and PYTHONPATH pointing to Blue's site-packages. A third
client used structural navigation. The clients shared a project index.

| Host | CPython common / choose | MCP common at line 5 | MCP choose at line 8 | Excluded |
| --- | --- | --- | --- | --- |
| Blue | 1 / 11 | shared, line 1 | blue, line 2 | green |
| Green | 1 / 22 | shared, line 1 | green, line 3 | blue |

The selected and common paths used one generation per client. The
unselected path returned `not-found` without hitting a traversal limit.
Querying Blue again after Green preserved Blue's original generation.

## Two independent failure modes

| Change in Blue's site-packages | CPython | Pyright CLI input | Fresh installed server | Original Blue session |
| --- | --- | --- | --- | --- |
| Add a contradictory stub next to the initializer | blue | `__init__.pyi` | green | Not sampled |
| Remove the stub and replace the initializer | green | `__init__.py` | green | blue, same generation |
| Remove the package from the import path | Missing module | reportMissingImports | Unavailable | blue, same generation |

**Freshness.** The [monitor](../../src/synapse/core/watch/semantic.py)
rechecks the declared inputs before serving a generation. Replacing the
package under the same interpreter path changed none of those inputs.
The original session still returned blue and excluded green after a
fresh client had already shown green. After removal, 24 paired queries
to a fresh server found neither the unchanged common path nor the
dependent path available. The original client continued to report both
the common path and blue. Restart the server after host package changes.

**Call evidence.** The deliberately contradictory stub re-exported
green while the implementation still re-exported blue. Pyright
reported no diagnostic error. A new session returned a verified path
to green and excluded blue. Both target declarations were genuine
local functions. Checking only endpoint ranges and rehashing previously
read files would miss the arrival of that stub. A restart cannot
reconcile incompatible static and runtime inputs.

The driver pins these counterexamples to the cycle 46 wheel. Its
assertions reproduce the observed behavior for comparison with a
future fix. They are not acceptance criteria for a replacement.

## Withdrawal and recovery

Creating a project .venv withdrew the active client's verified paths.
A new trusted session returned the same structural answer as the
untrusted peer. The fixture's .venv/bin/python marker stayed absent.
After restoring the external package and removing .venv, the active
client published a new generation for green. The recorded project
environment change triggered the refresh. Package restoration alone
was not tested as a recovery signal.

The [installed control](NATIVE-0.9-33.md) retained its cold idna path,
eight generations, withdrawal, cancellation and restart. The
[method control](NATIVE-0.9-35.md) retained its four idna witnesses
and three fixture generations. The [five-language replay](native34.py)
matched the cycle 46 baseline in all 159 comparison rows, including
146 ordered cases, three depth limits and ten batch and site summaries.
Ruff and strict mypy passed on the driver. The focused suites passed
67 tests with one AnyIO pytest deprecation warning.

## Reproduction

Use the [cycle 46 wheel and offline prerequisites](NATIVE-0.9-46.md#reproduction),
the [cycle 32 Pyright package](NATIVE-0.9-32.md), the cycle 33 idna
copy and the cycle 35 environment used by native35. This run used
macOS and Python 3.14.4. The driver installs from the local uv cache
and executes only the generated trusted fixture for the runtime probe.

```sh
umask 077
b="$PWD/.ai/cycle48"
prev="$PWD/.ai/cycle46"
mkdir -p "$b"
py="$prev/venv/bin/python"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1 GOPROXY=off GOSUMDB=off
export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
replay_cycle() {
  module="research.navigation.native$1"
  shift
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m "$module" "$@"
}
replay_cycle 48 "$PWD/.ai"
replay_cycle 33 "$py" "$(command -v node)" "$PWD/.ai/cycle32/tools/node_modules/pyright" \
  "$PWD/.ai/cycle33/real/idna"
replay_cycle 35 "$PWD/.ai"
replay_cycle 34 "$PWD/.ai" "$py" "$prev/csharp/out/bin/RoslynProject/release"
.venv/bin/python -m pytest -q tests/core/watch/test_project.py \
  tests/core/watch/test_semantic.py tests/core/semantics/test_pyright.py \
  tests/core/navigation/test_backend_path.py
```

[Cycle 49](../NEXT.md#09-cycle-49--python-import-evidence) will test
whether Pyright can identify intervening import evidence per call.
Keep the CLI text report diagnostic only. It establishes a useful
file dependency here but supplies no general per-call proof.
