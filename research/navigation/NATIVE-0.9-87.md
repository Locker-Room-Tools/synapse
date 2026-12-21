# 0.9 cycle 87 · Go upgrade compatibility

**A common v2 directory name is insufficient for a rolling upgrade.**
The unmodified server accepts v2 but ignores the SDK record. With
a trimmed helper it advertised verified calls and then failed to
return a path in all four migration cases. Giving just the old
server process the approved GOROOT restored verified edits in all
four. Keep v3 out of use while older servers still need to restart.

## Upgrade order

The [replay](native87.py) compared two isolated installations of
the same development wheel. Current uses the worktree wheel unchanged.
Candidate adds only the [SDK binding](NATIVE-0.9-85.md) and
[extended Go directory names](NATIVE-0.9-86.md). Neither label
denotes an upgrade from the released v0.8.0 package.

Each column represents a fresh trusted server. Read down a column
to change helpers and across a row to change servers. Both starting
layouts used the same working local binary. Stale means the child
inherited a nonexistent SDK path. The local v2 and portable v2 were
built from the same source with the same linker flags in separate
stores. Only the portable build used `-trimpath`.

| Selected helper | Current, unset | Candidate, unset | Current, stale | Candidate, stale |
| --- | --- | --- | --- | --- |
| Fixed local helper | Verified | Verified | Gap | Gap |
| Managed v1 without SDK record | Verified | Structural | Gap | Structural |
| Local v2 with SDK record | Verified | Verified | Gap | Verified |
| Portable v2 with SDK record | Gap | Verified | Gap | Verified |
| Portable v3 with SDK record | Structural | Verified | Structural | Verified |

- **Verified** required a go/packages path from Start to Leaf,
  current source and a different generation after saving an edit.
- **Structural** returned the same handles and a scoped indexed path.
  Doctor and the handshake advertised structural navigation only.
- **Gap** kept source readable. Doctor advertised verified paths,
  but [six path samples](native85.py) 200 ms apart returned unavailable
  with no generation, hops or path source. This is a bounded observation.

For a **fixed helper** and unset GOROOT, the candidate can start first.
For a **managed v1** without an SDK record, starting the candidate first
temporarily loses verified calls. A local v2 staged first preserved
them for both readers on this build host with unset GOROOT. Do not
distribute a build-host SDK path as a portable solution.

For a **portable v2**, preflight the approved SDK and pass it to any
remaining current server launches, including doctor. The scoped control
worked from both starting layouts with either ambient value. If the
host cannot control those launches, coordinate activation with the
server upgrade and plan for a gap during mixed operation. Rollback
to v2 alone does not repair the current server's SDK environment.
Leave workspace trust independent of all these steps.

## Interruption, rollback and restarts

Four isolated runs covered both starting layouts and both environments.
In each run the updater exited just before replacing `active`. Both
servers restarted with the old behavior. Retry reused the validated
helper and SDK record inodes. After v2 → v3 → v2 the previous v2
inventory and outcomes returned. Restoring v1 or removing the test
pointer for the original fixed layout restored the starting outcomes,
including the original gaps. The original executable retained its
inode, mode and digest. No old directory was repurposed.

Two live checks with GOROOT unset used the [process observer](host63.py).
One candidate started on the fixed helper before portable v2 activation.
One current server started on v1 before local v2 activation. Both
continued to use their original executables after a save. In each
case a fresh candidate used v2 and verified that same edit. Restart
to adopt a new helper or environment. Keep the older files intact.

Across 60 trusted starts, 31 verified edits, 10 returned structural
paths and 19 reproduced gaps. These counts include deliberate failures,
repeated transitions and four scoped controls. They do not estimate
failure rates in the field. All 60 paired untrusted starts returned
structural paths. All 120 doctor checks matched the respective
handshakes. Every session listed only orient and inspect.

## Scope and next step

No packaged code, agent settings or user environment changed. The host
store was private with one updater and a stable SDK. No other OS,
SDK replacement, concurrent updater or power loss was tested. Keep
automatic cleanup deferred. [Cycle 88](NATIVE-0.9-88.md) tested the Rust
analyzer and its decoder as one installation.

## Reproduction

Use macOS arm64, Go 1.26.2 on a trusted host PATH, Python 3.14.4,
cached Go modules, Python packages, grammars and tokenizer. Keep
assertions enabled. Local build digests serve as test inputs. The
wheel SHA-256 matched cycle 86 at
`5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`.
Apply both patches only to the copied candidate installation.

```sh
(
  set -eu
  umask 077
  unset GOROOT
  b=$(mktemp -d /private/tmp/go87.XXXXXX)
  logs="$b"
  export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0
  export GOVCS='*:off' GONOPROXY=none
  export GOENV=off
  mkdir "$b/source" "$b/artifacts"
  git archive 7e2f74c backends/go | tar -x -C "$b/source"
  (
    cd "$b/source/backends/go"
    go build -mod=readonly -buildvcs=false -o "$b/artifacts/first" .
    go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$b/artifacts/second" .
    go build -mod=readonly -trimpath -buildvcs=false -ldflags="-w" -o "$b/artifacts/third" .
    go build -mod=readonly -buildvcs=false -ldflags="-s -w" -o "$b/artifacts/bridge" .
  )
  (cd "$b/artifacts" && shasum -a 256 first second third bridge > "$b/approved")
  cat "$b/approved"
  (cd "$b" && go env GOROOT > sdk)
  uv build --offline --wheel --out-dir "$b/current"
  shasum -a 256 "$b"/current/*.whl
  for env in current-server bound; do
    uv venv --offline --python .venv/bin/python "$b/$env"
    py="$b/$env/bin/python"
    uv pip install --offline --link-mode=copy --python "$py" "$b"/current/*.whl
  done
  pkg=$("$py" -I -c 'from pathlib import Path; import synapse; print(Path(synapse.__file__).parent)')
  cp research/navigation/host85.py "$pkg/core/watch/sdk85.py"
  patch -p1 -d "$pkg" < research/navigation/sdk85.patch
  cp research/navigation/slots86.py "$pkg/core/watch/slots86.py"
  patch -p1 -d "$pkg" < research/navigation/slots86.patch
  pids=""
  for layout in fixed v1; do
    for ambient in unset stale; do
      uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
        -m research.navigation.native87 "$b" "$layout" "$ambient" \
        > "$logs/$layout-$ambient.log" 2>&1 &
      pids="$pids $!"
    done
  done
  failed=0
  for pid in $pids; do wait "$pid" || failed=1; done
  grep -h '^passed ' "$logs"/fixed-*.log "$logs"/v1-*.log
  test "$failed" = 0
  grep -h '^passed ' "$logs"/fixed-*.log "$logs"/v1-*.log | awk '{n[$6]++} END{for(i in n) print i,n[i]}'
  grep -h '^doctor ' "$logs"/fixed-*.log "$logs"/v1-*.log | sort | uniq -c
  grep -h '^structural False' "$logs"/fixed-*.log "$logs"/v1-*.log|wc -l
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native87 "$b" live > "$logs/live.log" 2>&1 || { tail -18 "$logs/live.log"; exit 1; }
  grep -E '^(live|go )' "$logs/live.log"
)
.venv/bin/python -m pytest -q research/navigation/test_native86.py research/navigation/test_native60.py research/navigation/test_native85.py research/navigation/test_native84.py research/navigation/test_native63.py tests/cli/test_doctor.py tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_go.py tests/core/navigation/test_backend_path.py tests/mcp/test_server.py
```

All 150 focused tests passed with the existing AnyIO pytest deprecation
warning. Ruff and strict mypy passed on the driver, source and tests.
