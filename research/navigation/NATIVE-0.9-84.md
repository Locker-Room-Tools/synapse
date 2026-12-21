# 0.9 cycle 84 · Offline Go helper installation

**Keep staging outside navigation. Require a working SDK before
activation.** The [host experiment](host84.py) installed one local
executable per directory and switched the existing
[active file](../../docs/installation.md#optional-tool-directories).
It recovered after two interrupted updates. A version check alone
accepted a helper that could not load even a one-file module.

For the first distribution, stage a host-approved, platform-specific
artifact with an independently supplied digest. Validate the staged
bytes and run a package check in the intended environment. Keep
workspace trust explicit. A portable binary still needs the SDK
location at server startup. [Cycle 85](NATIVE-0.9-85.md) tested that
handoff in a disposable installation.

## Why the first launch failed

All three offline builds used the same [helper](../../backends/go/main.go)
and reported `synapse-go/1`, Go 1.26.2, darwin and arm64. The first
trimmed build passed `--info` and doctor advertised verified paths,
but the path check timed out after 60 seconds. The observer saw
`--describe` without a subsequent call export. Running the same
description request directly isolated the difference.

| Build | Bytes | GOROOT unset | Host SDK in GOROOT |
| --- | ---: | --- | --- |
| First, `-trimpath` | 6,984,050 | package load failed | probe.go selected |
| Second, `-trimpath -ldflags="-s -w"` | 4,776,546 | package load failed | probe.go selected |
| Third, ordinary local build | 7,017,138 | probe.go selected | probe.go selected |

A second build in a different temporary directory reproduced both
trimmed binaries byte for byte. The ordinary build kept its size but
changed digest. The installed checks and SDK outcomes repeated.
These are same-host results.

The helper sets its subprocess PATH from `runtime.GOROOT()`.
The ordinary binary was tested on its build host. That success
does not establish portability. In the successful replay the driver
queried the local SDK outside the workspace and supplied its GOROOT
to both the staging process and the servers. The existing
[doctor check](NATIVE-0.9-83.md) reports a capability at startup.
It does not prove a generation will be published.

## Installation and recovery

The [driver](native84.py) used a fresh data directory in each run.
The artifact and expected identity came from a separate private host
directory. The replay recorded hashes immediately after the trusted
local build. It did not authenticate an external release.

1. Copy into a temporary directory on the destination filesystem.
   Check the single regular executable, mode and SHA-256 before
   executing it. Reject project paths and linked files.
2. Check protocol, compiler and platform. Load a disposable host
   module with `--describe` without touching user source. An invalid
   SDK rejected the update while the original selection stayed intact.
3. Rename the validated directory into an empty slot. Recheck the
   inventory and [replace the pointer](host60.py) atomically. Reuse
   an existing slot only if the installed contents match and pass
   validation. Repeating the current selection left the pointer intact.

| Interruption in a separate updater process | State after exit | Next action |
| --- | --- | --- |
| After a partial copy | v1 selected, no v2 slot | New server verified through v1 |
| After staging v2, just before pointer replacement | v1 selected, complete v2 inactive | New server verified through v1, retry reused the v2 executable inode |

Both injected exits bypassed normal cleanup. Private temporary files
can remain. The experiment assumes one writer, stable host directories
and ordinary process interruption. It does not cover simultaneous
installers, power loss or automatic garbage collection.

**An inactive slot can still be in use.** With v2 selected, replacing
v1 with the third build was rejected. The original v1 session then
processed an edit through v1. After rollback, the v2 session still
processed the next edit through v2. Two slots bound the number of
distinct retained builds to two. Further replacements need proof
that a slot has no remaining users or a different directory layout.

## Installed checks

- The [observer](host63.py) recorded helper paths and working
  directories without replacing the installed selector. Ten observed
  Start → Leaf checks passed across five sessions, including five
  fresh generations after edits. Both original inventories survived.
- Without the observer, a trusted session lacking the helper and
  three untrusted restarts with a helper returned structural paths.
  The trusted restart after rollback verified the call and a new edit.
- On a disposable copy of google/uuid v1.6.0, both sessions located
  NewString → NewRandom at `version4.go:22`, byte column 14, with
  the correct source. The untrusted hop was scoped. The trusted hop
  was verified by go/packages. All nine doctor runs matched the
  expected capability. Each session exposed only orient and inspect.
- The [rejection tests](test_native84.py) cover missing or truncated
  inputs, digest mismatch, checkout and linked paths, invalid slots,
  incompatible metadata and a failed package check. Rejected inputs
  left the old selection and inventory unchanged.

## Reproduction

Use macOS arm64, Python 3.14.4, Go 1.26.2, cached Go modules, Python
packages, grammars and tokenizer, and the trusted local uuid copy
under `.ai/cycle05/roots/uuid@v1.6.0`. Keep assertions enabled.
The wheel matched cycle 83 at SHA-256
`5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`.
The experiment changes no packaged code or agent configuration.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d /private/tmp/go84.XXXXXX)
  export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0
  export GOVCS='*:off' GONOPROXY=none
  mkdir "$b/source" "$b/artifacts"
  git archive 7e2f74c backends/go | tar -x -C "$b/source"
  (
    cd "$b/source/backends/go"
    go build -mod=readonly -trimpath -buildvcs=false -o "$b/artifacts/first" .
    go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$b/artifacts/second" .
    go build -mod=readonly -buildvcs=false -o "$b/artifacts/third" .
  )
  (cd "$b/artifacts" && shasum -a 256 first second third > "$b/approved")
  uv build --offline --wheel --out-dir "$b/current"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$b/venv/bin/python" "$b"/current/*.whl
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native84 "$b" > "$b/replay.log" 2>&1
  grep -E '^(go |doctor |interrupted |rejected |uuid |verified |structural )' "$b/replay.log"
  (
    cd "$b"
    mkdir probe
    printf 'module example.local/test\n\ngo 1.23\n' > probe/go.mod
    printf 'package probe\nfunc Leaf() int { return 11 }\nfunc Start() int { return Leaf() + 0 }\n' > probe/probe.go
    printf '{"Root":"%s/probe","Build":{"GOOS":"darwin","GOARCH":"arm64","Compiler":"go1.26.2","Tags":[]}}' "$b" > request.json
    for name in first second third; do
      "artifacts/$name" --info
      env -u GOROOT "artifacts/$name" --describe < request.json
      GOROOT="$(go env GOROOT)" "artifacts/$name" --describe < request.json
    done
  )
)
.venv/bin/python -m pytest -q research/navigation/test_native84.py research/navigation/test_native63.py tests/cli/test_doctor.py tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_go.py tests/core/navigation/test_backend_path.py tests/mcp/test_server.py
```

The focused suite passed 118 tests with one AnyIO pytest deprecation
warning. Ruff and strict mypy passed on the three research files.
