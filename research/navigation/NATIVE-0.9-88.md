# 0.9 cycle 88 · Offline Rust upgrades

**Publish rust-analyzer and its SCIP decoder as one directory.**
The [installed replay](native88.py) rejected both damaged candidates,
retained v1 after two interrupted updates and verified five responses to two edits
across open sessions during activation and rollback. No production
installer, selector or MCP contract changed.

## What carried over from Go

The [host experiment](host88.py) retained a private store, one writer,
a separate reference inventory, validation before activation and
[atomic replacement of the active file](host60.py). A complete
directory can be reused after interruption if its contents still
match. An occupied directory with different contents is rejected.

Rust adds two checks to the [Go staging experiment](NATIVE-0.9-84.md).

1. Validate all 372 regular files together. Compare relative paths,
   modes and SHA-256 digests, including 371 files under
   `scip/node_modules`. Reject linked files and directories, hard-linked
   files and special entries. Check the source, the staged copy before
   and after its probe, and the final installation before switching.
2. Run an isolated installed server on a generated two-crate Cargo
   workspace with the staged directory selected in private test data.
   Require a verified `client::run` → `engine::choose` call on line 1
   with the expected caller source. A version string and an empty
   SCIP decode cannot establish this. Grant only the fixture
   for this check. The real project needs its own grant.

For a retry or rollback, the probe runs on a separate copy of the
approved files. The updater compares the occupied directory against
the same inventory and never replaces it. Fresh sessions then test
the actual selection. No Cargo build runs in the updater's target
project as part of staging.

## Results

| Event | Observed outcome |
| --- | --- |
| Remove `@scip-code/scip/dist/scip_pb.js` or change the analyzer bytes | Both candidates failed inventory checks before execution. No v2 directory appeared. |
| Stop the updater before renaming the checked directory | No v2 was published. A fresh server verified the call on v1. |
| Stop after publication, before switching active | The v1 pointer kept its inode. A fresh server used v1. Retry kept the v2 analyzer and decoder inodes. |
| Activate v2 and add `+ 1` | Both open trusted servers returned fresh generations with their own tools and the edited source. |
| Roll back to v1 and change to `+ 2` | Both previous sessions and a new v1 session verified the edit. A separate ordinary server verified it again after restart. |

The [observer](observe62.py) checked the executable paths for both
SCIP export and LSP, plus the decoder working directory. Ten trusted
path checks used the observer. All five checks after saves advanced
the generation for that session. Both final inventories matched the
approved copy. Three trusted doctor runs reported verified path
support and two untrusted runs reported structural navigation only.

An untrusted session stayed open across both edits. It and a fresh
untrusted session returned current source in all four checks with no
observed analyzer or decoder launch. The structural search returned
`not-found` for the cross-crate call each time. That result cannot
rule out a call. Every session exposed only orient and inspect.

The [13 rejection tests](test_native88.py) include a failed call
probe, a file removed after the probe, invalid destinations, linked
and extra entries, mode changes, and an occupied slot. Each preserved
the previous pointer and files.

## Limits and next step

Both directories contained the same pinned versions. The replay covers
installation and selection across paths. Compatibility with a
different compiler or analyzer release remains open. The host supplied stable
Node, Rust libraries, sources and offline caches. The test reference
is a trusted local copy. Distribution needs independent approval.
Process exits can leave temporary directories. Concurrent updaters,
power loss, automatic cleanup, Linux and Windows remain untested.

[Cycle 89](NATIVE-0.9-89.md) reused the inventory and call checks
for independent TypeScript and Pyright updates on one Node host.

## Reproduction

Use macOS arm64, Python 3.14.4, rust-analyzer and rustc 1.92.0,
Node 26.13.0, @scip-code/scip 0.10.0 and @bufbuild/protobuf 2.17.0.
Use the cached [cycle 61 inputs](NATIVE-0.9-61.md), Cargo cache,
Python packages, tokenizer and installed grammars. The local decoder
cache points to an external directory. Resolve that trusted source
once and copy the actual tree into private storage. No links are
allowed in the staged bundle. The unmodified wheel matched cycle 87
at SHA-256
`5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d /private/tmp/rust88.XXXXXX)
  logs="$b"
  export RUSTUP_TOOLCHAIN=stable RUSTUP_AUTO_INSTALL=0 CARGO_NET_OFFLINE=true
  export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/target"
  export CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib" NODE_COMPILE_CACHE="$b/node-cache"
  export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
  unset SYNAPSE_TRUSTED_WORKSPACE
  uv build --offline --wheel --out-dir "$b/dist"
  uv venv --offline --python .venv/bin/python "$b/venv"
  py="$b/venv/bin/python"
  uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
  shasum -a 256 "$b"/dist/*.whl
  mkdir -p "$b/approved/scip"
  cp .ai/cycle09/bin/rust-analyzer "$b/approved/"
  modules=$(cd .ai/cycle09/batch/node_modules && pwd -P)
  cp -R "$modules" "$b/approved/scip/"
  (cd "$b/approved" && ./rust-analyzer --version && rustc --version && cargo --version && node --version)
  find "$b/approved" -type f | wc -l
  cp -R "$b/approved" "$b/artifact"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native88 "$b" > "$logs/final.log" 2>&1
  grep -E '^(verified|structural|preserved|rejected|doctor)' "$logs/final.log"
)
.venv/bin/python -m pytest -q research/navigation/test_native88.py research/navigation/test_native61.py tests/core/semantics/test_rust_scip.py research/navigation/test_native86.py research/navigation/test_native60.py research/navigation/test_native85.py research/navigation/test_native84.py research/navigation/test_native63.py tests/cli/test_doctor.py tests/core/watch/test_project.py tests/core/watch/test_semantic.py tests/core/semantics/test_go.py tests/core/navigation/test_backend_path.py tests/mcp/test_server.py
```

All 188 focused tests passed with the existing AnyIO pytest deprecation
warning. Ruff and strict mypy passed on the research files, source and tests.
