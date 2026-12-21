# 0.9 cycle 25 · Backend paths over stdio

Two independent SDK client processes navigated the same workspace
through separate stdio servers. The ordinary client kept reading source
while the explicitly configured server analyzed edits, lost a Go build
and shut down during a Rust export. A fresh server recovered the Rust
path. This control used macOS arm64 and ordinary SDK disconnects.

## Process ownership

The [driver](native25.py) starts an independent Python peer that owns
an SDK session with `synapse serve --workspace`. The driver itself opens
a second SDK session with a trusted test launcher. That launcher binds
one semantic workspace through [cycle 24 registration](NATIVE-0.9-24.md)
and surrounds the FastMCP stdio loop with the provider's watch context.
Both processes start in the worktree outside the test project. The
driver creates the shared event watcher and stops it only after both
clients have finished. The probe environment suppresses update and
maintenance work.

The client checks SDK protocol exceptions and keeps stderr separate.
The launcher records its PID, completion marker, producer generation
and expected failure in a private control directory outside the project.
The driver can hold the producer there to test pending requests. No MCP
argument or project file activates a provider. The CLI, packaged runtime
and two public tool schemas are unchanged.

## Assertions

- The ordinary client obtains handles through orientation. The scoped
  client reproduces the same page and caller source without passing
  `workspace_path`. During the initial hold, path inspection returns
  `unavailable`. An absolute override to a separate Python root resolves
  a structural path.
- Direct paths use the configured default root. Requests with an explicit
  intermediate handle use the absolute project root. Both pass the
  [same checks as the in-memory replay](native24.py) on handles, source,
  generation, provider, version, physical invocation coordinates, single
  text payload and budget.
- Go returns `main → direct → Blue.Run`. Replacing only the factory
  switches the target to `Green.Run` in a new generation. The old route
  becomes a miss. Returning an unknown type produces a real package
  failure. The path is unavailable while the ordinary client can read the
  faulty source. Restoring the factory recovers Blue in a third generation.
- Rust returns `run → choose → fast::value` with the forwarded feature.
  After editing only the dependency, the driver observes a running
  rust-analyzer child with its own process group and closes the SDK
  session. The launcher leaves its watch context and exits. The driver
  checks that the server PID and observed analyzer process group have
  disappeared. A new stdio server returns the original route under a
  fresh generation after the edit is reverted.
- For each language, the ordinary client observes a further edit after
  the scoped server closes. The original shared PID and workspace session
  remain unchanged. The caller file stays byte-identical throughout.

## Observations

| Operation, ms | Run 1 | Run 2 |
| --- | ---: | ---: |
| Go factory source visible | 69.8 | 74.1 |
| Go server shutdown after recovery | 173.0 | 150.5 |
| Rust dependency source visible | 103.3 | 76.0 |
| Rust server shutdown with active analyzer | 170.7 | 210.2 |

Source waits begin immediately after atomic replacement and include
orientation, source inspection and 25 ms polling through the ordinary
peer. Shutdown includes SDK teardown and process checks. The second run
overlapped the test suite. These are small fixture observations. They
do not measure time to refreshed semantic evidence or establish a
latency distribution.

The [EOF regression test](test_native25.py) substitutes local executable
fixtures for Cargo and the analyzer. It waits for the export process
before disconnecting and checks both process group removal and graceful
launcher exit without a Rust installation.

The in-memory replay passed again. All eight fixed Rust route files
matched cycle 16, including 88 original positives. All six Go files
matched cycle 21. The Rust feature, Go dependency and Roslyn import
controls also passed.

## Reproduction

Use the trusted tools, installed grammars, events extra and offline
caches from [cycle 24](NATIVE-0.9-24.md#reproduction). Run from the
worktree root with the prebuilt Go helper and local Rust decoder.

```sh
b="$PWD/.ai/cycle25"
d="$PWD/.ai/cycle09"
mkdir -p "$b/go"
export CARGO_HOME="$d/cargo" CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export RUSTUP_TOOLCHAIN=stable
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
export GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GONOPROXY=none GOVCS='*:off'
export GOWORK=off GOENV=off GOPACKAGESDRIVER=off CGO_ENABLED=0 GOFLAGS=
(cd backends/go && go build -mod=readonly -o "$b/go/go-evidence" .)
.venv/bin/python -m pytest -q research/navigation/test_native25.py
.venv/bin/python -m research.navigation.native25 "$b/go/go-evidence" \
  "$d/bin/rust-analyzer" "$(command -v node)" "$d/batch"
```

## Boundaries

The test launcher knows these two fixtures and their input sets. It
runs on explicitly trusted projects with caller-selected tools. An
ordinary SDK disconnect closes stdin. Abrupt server termination, native
Windows cleanup, descendant processes outside the observed group and
multi-provider ownership remain unverified. Keep the two tools and
make any production activation an explicit host decision.
