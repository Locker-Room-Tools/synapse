# 0.9 cycle 85 · Go SDK selection for portable helpers

**Keep the approved SDK path with each Go helper. Check it again when
a trusted server starts.** The [offline updater](host84.py) exits
before the server starts. Setting GOROOT during setup alone left the
trimmed helper unable to load packages in two of three launches.
The [disposable server patch](sdk85.patch) recovered all three,
including an edit in each session. No shipped behavior changed.

## Separate processes

The [replay](native85.py) used the same wheel, helper bytes and
one-file module for both trimmed runs. Each cell starts a fresh
installed stdio server with an explicit grant. The baseline updater
ran its package check with the correct GOROOT in its own environment.
The candidate installed with a stale ambient value. A trusted host
supplied the SDK location independently before either installation.

| Server and helper | GOROOT unset | Correct | Stale |
| --- | --- | --- | --- |
| Original, trimmed | unavailable | verified | unavailable |
| Original, untrimmed | verified | verified | unavailable |
| Candidate, trimmed | verified | verified | verified |

The original doctor reported support for verified paths in all six
cases. In each failing case a direct `--describe` returned
`package load failed`. Source was readable, but six path samples
200 ms apart returned unavailable without a generation, hops or
source payload. The handshake records capability. It cannot certify
an individual query.

## Selection and recovery

1. The host resolves Go outside the project. During staging, include
   the absolute SDK path in a read-only `goroot` file beside the
   approved executable. Check the inventory, [SDK identity](host85.py)
   and a disposable module before switching `active`. The two files
   travel together through selection and rollback.
2. After the usual grant and manifest checks, read the record from
   the selected directory. Reject project paths, linked records and
   linked Go executables. Probe the absolute Go binary from the helper
   directory. Require the helper protocol, host OS, architecture and
   compiler version to agree. Check the compiler and runtime directory
   too. An isolated copy of the real `bin/go` still reported Go 1.26.2
   without either.
3. Pass the approved GOROOT to the helper's info, description and
   export processes. Leave the parent environment alone. The existing
   [Go helper](../../backends/go/main.go) limits PATH to the SDK bin
   directory and disables toolchain downloads. A project `bin/go`
   placed first on PATH never ran.

Four rejected updates (absent SDK, version mismatch, incomplete SDK
and project root) left the pointer inode and complete first inventory
unchanged. The next valid update selected the stripped trimmed build
in v2. Start → Leaf had a new verified generation after each of four
edits across v1 and v2. The [cycle 84 replay](NATIVE-0.9-84.md) also
passed again with its original installation mode.

On google/uuid v1.6.0 with stale ambient GOROOT, NewString → NewRandom
matched `version4.go:22`, byte column 14 and the same source with and
without trust. Only the trusted hop carried backend evidence. The
untrusted module also stayed structural. Each session exposed exactly
orient and inspect.

Five trusted restarts with a good ambient SDK used structural paths
when the selected record was missing, named an absent, incompatible or
incomplete SDK, or pointed at the workspace. Doctor agreed on all
five. The candidate deliberately requires the record for managed Go
directories. Existing managed installations would need validation and
restaging before rollout. The fixed helper location is unchanged.

## Limits and next step

The private host store has one writer. SDK approval and stability are
host responsibilities. Path checks and version equality cannot establish
provenance or detect all SDK damage. A shell stub simulated the version
mismatch. No second compiler, SDK change during a session, Windows or
Linux run was tested. Exact version matching may reject compatible SDKs.
Keep this policy experimental.

[Cycle 86](NATIVE-0.9-86.md) tested a third update while both older
directories still served sessions.
Preserve each helper and its SDK binding until it is safe to retire.

## Reproduction

Use macOS arm64, Go 1.26.2 on a trusted host PATH, Python 3.14.4,
cached Go modules, Python packages, grammars and tokenizer, and the
trusted copy at `.ai/cycle05/roots/uuid@v1.6.0`. Keep assertions on.
The local build supplies test digests. A distributor must supply
independent approval. The wheel matched cycle 84 at SHA-256
`5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`.
Apply the patch only to the separate copied installation.

```sh
(
  set -eu
  umask 077
  unset GOROOT
  b=$(mktemp -d /private/tmp/go85.XXXXXX)
  logs="$b"
  export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0
  export GOVCS='*:off' GONOPROXY=none
  export GOENV=off
  mkdir "$b/source" "$b/artifacts"
  git archive 7e2f74c backends/go | tar -x -C "$b/source"
  (
    cd "$b/source/backends/go"
    go build -mod=readonly -trimpath -buildvcs=false -o "$b/artifacts/first" .
    go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$b/artifacts/second" .
    go build -mod=readonly -buildvcs=false -o "$b/artifacts/third" .
  )
  (cd "$b/artifacts" && shasum -a 256 first second third > "$b/approved")
  cat "$b/approved"
  (cd "$b" && go env GOROOT > sdk)
  uv build --offline --wheel --out-dir "$b/current"
  uv venv --offline --python .venv/bin/python "$b/venv"
  uv pip install --offline --python "$b/venv/bin/python" "$b"/current/*.whl
  shasum -a 256 "$b"/current/*.whl
  uv venv --offline --python .venv/bin/python "$b/bound"
  py="$b/bound/bin/python"
  uv pip install --offline --link-mode=copy --python "$py" "$b"/current/*.whl > "$logs/bound-install.log" 2>&1
  pkg=$("$py" -I -c 'from pathlib import Path; import synapse; print(Path(synapse.__file__).parent)')
  cp research/navigation/host85.py "$pkg/core/watch/sdk85.py"
  patch -p1 -d "$pkg" < research/navigation/sdk85.patch
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native85 "$b" > "$b/replay.log" 2>&1
  grep -E '^(control|doctor|candidate|rejected|uuid|verified|structural|updated)' "$b/replay.log"
)
.venv/bin/python -m pytest -q research/navigation/test_native85.py research/navigation/test_native84.py research/navigation/test_native63.py tests/cli/test_doctor.py tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_go.py tests/core/navigation/test_backend_path.py tests/mcp/test_server.py
```

The focused suite passed 127 tests with one AnyIO pytest deprecation
warning, including [record rejection checks](test_native85.py).
Ruff and strict mypy passed on the research files, the worktree
source and tests, and the changed candidate modules.
