# 0.9 cycle 86 · Third Go helper update

**Use a new directory for the third build. Keep all three while
servers are open.** In the [installed replay](native86.py), three
servers verified the same edit using three different helper paths.
After rollback, all three and a fresh fourth server verified the next
edit. The [cycle 85 reader](NATIVE-0.9-85.md) kept structural access
but lost verified paths when starting with v3 selected. Upgrade
readers before publishing a name they cannot interpret.

## Selection

The [updater](host84.py) still validates approved bytes, the SDK
record and a local test module before publication. With an SDK binding,
it and the [disposable selector patch](slots86.patch) share a
[bounded reader](slots86.py). The host supplies a positive directory
number. The name is a lowercase v followed by one to nine ASCII digits,
without leading zeros or a newline. Reading eleven bytes catches a
suffix on the longest valid name. The number says nothing about the
compiler or artifact identity.

The candidate extends names only for Go. Other families and the
[original host operations](host60.py) by default retain v1 and v2.
The candidate also rejects hard-linked pointers for every family.
An absent pointer still permits the fixed layout. A malformed pointer
prevents an update and leaves the server structural. The host owns the
private store and serializes writes. No change shipped in the package.

## Installed evidence

All three helpers came from the same Go source with different linker
flags and distinct SHA-256 digests. The ambient GOROOT pointed to an
absent directory. Each installation held its own read-only record of
the same approved SDK. The [observer](host63.py) recorded actual
executables and working directories without replacing selection.

| Event | Observed outcome |
| --- | --- |
| Attempt to install build three over v1, then v2 | Both refused. The active file retained its inode and both inventories survived. |
| Updater exits immediately before renaming the staged directory | No v3 published. A fresh server verified Start → Leaf through v2. |
| Updater exits after directory publication, before replacing active | v2 still served a new session. Retry validated v3 and reused both file inodes. |
| Select v3 and edit the module | The original v1 and v2 sessions and a new v3 session each launched their own helper for description and export. |
| Roll back to v1 and revert the edit | A new session used v1. All four sessions returned fresh evidence. All three inventories and SDK records survived. |

The 13 observed Start → Leaf checks returned 13 distinct generations,
including seven checks after saves. Both default MCP tools were present
in every session. With v3 selected, the untrusted candidate and the
trusted cycle 85 server returned the same structural handles and scoped
path. All four doctor checks matched their respective capabilities.
After rollback the older reader verified the path and a further edit.

The [rejection tests](test_native86.py) cover invalid names, separators,
overlong input, non-ASCII digits, links and the two-name reader.
The installed Go selector also accepted v10 and v999999999 in a direct
boundary check. No concurrent writers or power failures were simulated.

## Cleanup and rollout

An inactive directory can still serve future exports. An idle server
can launch its helper again after a save. Neither pointer age nor the
absence of a running helper proves that the directory is unused.
Keep the active and rollback targets. For offline cleanup, stop all
readers and writers and prevent restarts during removal. Online cleanup
would need every reader to hold a reference for its full session and
coordinate acquisition with deletion, including startup and crashes.
Older readers have no such protocol. Limit removal to known host-owned
directories and leave the external SDK alone. Interrupted staging can
also leave private temporary files. This experiment deletes nothing
from a real installation.

[Cycle 87](NATIVE-0.9-87.md) tested both upgrade orders from fixed
and managed layouts, restarting both readers after each switch.

## Reproduction

Use macOS arm64, Python 3.14.4, Go 1.26.2 on a trusted host PATH,
cached modules, Python packages, grammars and tokenizer. Keep assertions
enabled. The two copied installations use the same wheel as cycle 85
(SHA-256 `5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`).
The local digests are fixtures. Distribution needs independent approval.

```sh
(
  set -eu
  umask 077
  unset GOROOT
  b=$(mktemp -d /private/tmp/go86.XXXXXX)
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
    go build -mod=readonly -trimpath -buildvcs=false -ldflags="-w" -o "$b/artifacts/third" .
  )
  (cd "$b/artifacts" && shasum -a 256 first second third > "$b/approved")
  cat "$b/approved"
  (cd "$b" && go env GOROOT > sdk)
  uv build --offline --wheel --out-dir "$b/current"
  shasum -a 256 "$b"/current/*.whl
  for env in legacy bound; do
    uv venv --offline --python .venv/bin/python "$b/$env"
    py="$b/$env/bin/python"
    uv pip install --offline --link-mode=copy --python "$py" "$b"/current/*.whl
    pkg=$("$py" -I -c 'from pathlib import Path; import synapse; print(Path(synapse.__file__).parent)')
    cp research/navigation/host85.py "$pkg/core/watch/sdk85.py"
    patch -p1 -d "$pkg" < research/navigation/sdk85.patch
  done
  cp research/navigation/slots86.py "$pkg/core/watch/slots86.py"
  patch -p1 -d "$pkg" < research/navigation/slots86.patch
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native86 "$b" > "$logs/replay.log" 2>&1
  grep -E '^(go |doctor|refused|verified|structural|preserved)' "$logs/replay.log"
  mkdir "$b/check"
  cp -R "$pkg" "$b/check/"
  PYTHONPATH="$b/check" .venv/bin/python -c 'from synapse.core.watch import project; print(project.__file__); assert hasattr(project, "read_slot")'
  PYTHONPATH="$b/check" .venv/bin/python -m pytest -q research/navigation/test_native86.py
)
.venv/bin/python -m pytest -q research/navigation/test_native86.py research/navigation/test_native60.py research/navigation/test_native85.py research/navigation/test_native84.py research/navigation/test_native63.py tests/cli/test_doctor.py tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_go.py tests/core/navigation/test_backend_path.py tests/mcp/test_server.py
```

The focused suite passed 150 tests. The 21 cycle 86 tests also passed
against the patched installation. Both runs reported the existing
AnyIO pytest deprecation warning. Ruff and strict mypy passed on the
research changes, worktree source and tests, and changed candidate
modules. Linux and Windows remain untested.
