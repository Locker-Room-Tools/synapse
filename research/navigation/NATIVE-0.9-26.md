# 0.9 cycle 26 · Trusted Go modules

The installed stdio server verified a path in google/uuid from an
empty index. Changing only the module name produced a new generation
for the same two handles. A second, structural client continued to
navigate during an invalid build and after the trusted server closed.

## Trust and selection

The launcher grants trust for one canonical absolute workspace via
`SYNAPSE_TRUSTED_WORKSPACE`. This is a process-level experiment.
The host must control the environment, data directory and tools.
A parent path, project file or MCP parameter cannot grant trust.
The [selector](../../src/synapse/core/watch/project.py) requires a regular
root `go.mod` and a matching prebuilt `bin/synapse-go` under the Synapse
data root outside the checkout. The wheel contains the Python integration
only. A two-second `--info` probe checks protocol, compiler and native
target before binding a workspace. It does no package loading.

The monitor captures local `.go`, `go.mod` and `go.sum` files, including
local replacements. The worker runs the [offline helper](../../backends/go/main.go)
with `--describe` for each new generation. It checks the native target,
compiler and empty tag list. The export must reproduce the entire
evaluated description and agree with the captured input hashes. No
navigation request runs a toolchain. As in earlier cycles, reading a
published path still rechecks the full inventory for missed edits.

## Installed server replay

The [driver](native26.py) used an isolated wheel environment and launched
`python -I -m synapse serve --workspace` over stdio on macOS arm64 with
Python 3.14.4 and Go 1.26.2. The development wheel still carries version
0.8.0. The comparison tag for the fixed replay remains v0.8.0 at 99a123c.
All project edits, fake tools and data stores were temporary.

| Control | Observed result |
| --- | --- |
| Missing executable, incompatible protocol, parent grant | Ordinary handshake, same orientation |
| Fresh copy of google/uuid v1.6.0 | Verified `NewString → NewRandom` in version4.go at declaration lines 21 and 39 |
| Rename only the module in go.mod | Same verified path under a different generation |
| Trusted and ordinary sessions on the [two-package fixture](native19.py) | Identical two schemas, orientation and ordinary inspection. Separate path scopes |
| Change factory result from Blue to Green | Verified the new receiver and stopped returning the old route |
| Add and remove a Go file, rename module and import | New generation after each change |
| Invalid receiver type, then correction | Twelve unavailable responses without paths or excerpts, then verified Blue again |
| Disconnect during a deliberately stalled description | Helper process group gone. Structural peer retained its original path response |

The fixture produced six distinct verified generations. The final replay
observed the Green source at 89.5 ms and the verified path at 173.0 ms
after saving. The driver polls source first, then paths. These are
observation times on a small fixture, with no latency guarantee.

The trusted handshake added 26 tokens measured as the difference between
the complete server instructions encoded with o200k_base. The ordinary
handshake and tool schemas added zero. Clients can distinguish structural
and verified scopes, unpublished graphs and mid-read invalidation.
The [MCP race test](../../tests/mcp/test_backend_path.py) exercises
`stale` deterministically. This checks the protocol. Agent interpretation,
mode adoption and net token savings still require paired trials.

## Regression controls

- The [Go replay](NATIVE-0.9-21.md) matched all six saved files.
  The provider verified 1,122 paths and v0.8.0 verified 773. Both
  rejected the 31 negative controls. The dependency replay also passed.
- The [Rust replay](NATIVE-0.9-16.md) matched all eight saved files,
  including the 88 default paths. The forwarded feature, invalid
  selection, late reply and [stdio disconnect](NATIVE-0.9-25.md) passed.
- The [Roslyn control](NATIVE-0.9-22.md) matched the clean 15-input
  project and rejected the stale import hash.
- Ruff, strict mypy and the full Python suite passed with 3,145 tests,
  20 skips and one AnyIO pytest deprecation warning.

## Reproduce

Use the worktree environment with the events extra, installed Go grammar,
cached offline wheel dependencies, Go helper dependencies and google/uuid
v1.6.0. The driver needs POSIX process groups. Use a fresh output directory.

```sh
umask 077
b="$PWD/.ai/cycle26"
mkdir -p "$b/go"
export GOWORK=off GOENV=off GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off
export GOVCS='*:off' GONOPROXY=none CGO_ENABLED=0
(cd backends/go && go build -mod=readonly -o "$b/go/go-evidence" .)
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
uv pip install --offline --python "$b/venv/bin/python" "$b"/dist/*.whl watchfiles
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native26 \
  "$b/venv/bin/python" "$b/go/go-evidence" \
  "$(go env GOMODCACHE)/github.com/google/uuid@v1.6.0"
```

## Decision

Repeat this [host contract on Cargo](../NEXT.md#09-cycle-27--trusted-rust-workspaces)
before extending it to other languages. Keep a single trust decision and
automatic selection. Tool provisioning, alternate targets, mixed roots,
external cache changes and large-tree inventory cost remain open. Restart
after external changes. A working directory with a Go manifest alone
never authorizes execution.
