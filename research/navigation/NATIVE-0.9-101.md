# 0.9 cycle 101 · Offline Rust delivery

**Ship rust-analyzer and both decoder packages together. Keep the
host toolchain and Cargo dependencies separate.** A missing locked
crate prevented the installed server from verifying a local call.
After restoring that crate, a fresh server verified the unchanged
source. The original session recovered on the next source edit.

## Installed results

The [replay](native101.py) ran the same development wheel in two
fresh homes on macOS 27.0.1 arm64. The [launcher](host91.sh)
blocked outbound IP and access to the checkout, developer Cargo
registry and npm cache. Each environment used 36 Python wheels,
67 cached grammars, an offline Codex installation and an initially
empty Cargo home.

Both projects called `run → choose` at src/lib.rs:1. One had no
dependencies. In the other, choose used itoa::Buffer to format
a number. The measured edge stayed local. Both projects had a
lockfile before starting Synapse.

| State | Trusted path | Untrusted path |
| --- | --- | --- |
| Plain project with installed tools | Verified initially and after a save | Structural, found |
| Locked project with index and no crate archive | 6/6 unavailable | Structural, found |
| Restore the archive and pass cargo check --frozen | Original session still unavailable in 6/6 requests | Same source |
| Start another server without changing the project | New server verified the call. Original still unavailable in 6/6 requests | Same source |
| Save twice in the locked project | Original session verified both changes | Structural, found after both saves |

Each group of six requests used a 500 ms pause between polls.
Unavailable responses carried no generation, nodes, hops or path
source. Ordinary source inspection still worked. A failed
[semantic job](../../src/synapse/core/watch/semantic.py) keeps its
requested snapshot until invalidation. The external Cargo cache
is outside the tracked project inputs. Advise a server restart
after repairing the cache. Avoid retrying every failed project on
every navigation request.

Across the three live saves the original handles resolved, the
caller excerpt showed the new arithmetic and each backend response
identified rust-analyzer and the correct site. Consecutive verified
states in the same session had different generations. The first
locked save recovered from an unavailable state. Final fresh servers
verified both projects. Every session listed only orient and inspect.
The manifests, lockfiles, Codex configuration and selected tool
inventories were unchanged. Cargo check used an external target.

## Delivery inputs

| Approved input | Archive bytes | Installed location relative to the selected slot |
| --- | ---: | --- |
| rust-analyzer 1.92.0 for aarch64-apple-darwin | 7,818,744 | rust-analyzer |
| @scip-code/scip 0.10.0 | 36,821 | scip/node_modules/@scip-code/scip/ |
| @bufbuild/protobuf 2.17.0 | 254,167 | scip/node_modules/@bufbuild/protobuf/ |

The three archives produced 371 files and 40,259,983 bytes.
All 370 decoder files matched the expanded [cycle 88](NATIVE-0.9-88.md)
inputs by content. The only omitted file was npm's generated
773-byte .package-lock.json. No npm installation or scripts ran in
the sandbox. The [single-writer staging fixture](host88.py) checked
paths, modes and digests, then verified a real call in a separate
trusted crate with its own Cargo home before activating v1.

On each host, removing the analyzer, SCIP's dist/scip_pb.js or
protobuf's dist/esm/index.js rejected v2 before execution. All six
attempts preserved v1, its active file inode and inventory. No v2
directory appeared. These checks belong to the research installer.
The wheel does not provision external tools or grant trust.

**Host prerequisites.** The server used Node 26.13.0, rustc 1.92.0
(ded5c06cf), Cargo 1.92.0 (344c4567c) and matching rust-src. The
toolchain bin directory was on PATH and its lib directory on
DYLD_LIBRARY_PATH. The replay checked the rust-src library lockfile
digest and presence of the core source. The [standard library
metadata check](NATIVE-0.9-43.md#offline-check) failed on hashbrown
in both empty caches. The local edge still verified. This does not
establish complete standard library resolution or coverage of
external calls. [SCIP omissions](NATIVE-0.9-70.md) also remain possible.

**Project prerequisites.** The locked fixture used three registry
files totaling 26,293 bytes. The 76-byte config.json and 10,203-byte
sparse index entry sufficed to generate Cargo.lock offline. Frozen
metadata still failed until the 16,014-byte itoa-1.0.19.crate was
available. Its SHA-256 matched the lockfile. The plain fixture used
no crate archives. These inputs are specific to Cargo 1.92.0 and
these fixtures. See the [host setup](../../docs/installation.md#offline-rust-tools-for-the-development-build).

## Reproduction

Use the [cycle 97 wheel](NATIVE-0.9-97.md#reproduction) from
PREVIOUS/package/ (development label 0.8.0, SHA-256
`26597f4ec9682e7943e67d9ae34b38172c54d6962a68c81c8737d950e97a4613`),
Python 3.14.4, uv 0.11.6 and the shared launcher prerequisites
from [cycle 100](NATIVE-0.9-100.md#reproduction). Preparation uses
the retained cycle 9 analyzer archive, decoder lock and local npm
and Cargo caches. Alternatively copy the three approved archives
into inputs/ as ra.tar.xz, scip-0.10.0.tgz and protobuf-2.17.0.tgz.
The replay pins all three digests. Local checksums alone do not
establish publisher authenticity. The commands retain both hosts.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/rust101.XXXXXX)
echo "$b"
unset SYNAPSE_TRUSTED_WORKSPACE GOROOT NODE_PATH
shasum -a 256 "$PREVIOUS"/package/*.whl
mkdir -p "$b/inputs/wheels"
cp "$PREVIOUS"/package/*.whl "$b/inputs/wheels/"
cp .ai/cycle09/ra.tar.xz "$b/inputs/"
.venv/bin/python - "$b/inputs" "$(npm config get cache)" <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
lock = Path(".ai/cycle09/batch/node_modules/.package-lock.json")
for key, meta in json.loads(lock.read_bytes())["packages"].items():
    archive = Path(sys.argv[1]) / Path(meta["resolved"]).name
    digest = base64.b64decode(meta["integrity"].removeprefix("sha512-")).hex()
    source = Path(sys.argv[2]) / "_cacache/content-v2/sha512" / digest[:2] / digest[2:4] / digest[4:]
    raw = source.read_bytes()
    assert hashlib.sha512(raw).hexdigest() == digest
    archive.write_bytes(raw)
    print(archive.name,len(raw),hashlib.sha256(raw).hexdigest())
PY
r=index.crates.io-1949cf8c6b5b557f
for f in "index/$r/config.json" "index/$r/.cache/it/oa/itoa" "cache/$r/itoa-1.0.19.crate"; do
  mkdir -p "$b/inputs/registry/$(dirname "$f")"
  cp "$HOME/.cargo/registry/$f" "$b/inputs/registry/$f"
done
uv pip install --offline --link-mode=copy --target "$b/resolved" --python .venv/bin/python "$b"/inputs/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$b/inputs/grammars"
.venv/bin/python -I research/navigation/pack91.py prepare "$b"
mkdir -p "$b/research/navigation"
for name in host57 host60 host88 slots86 native91 native93 native94; do
  cp "research/navigation/$name.py" "$b/research/navigation/"
done
for arm in plain locked; do
  sh research/navigation/host91.sh "$b" "$arm" native101 > "$b/$arm.log" 2> "$b/$arm.err"
  .venv/bin/python -I research/navigation/pack91.py check "$b"
  grep -E '^(stdlib|layout|missing|rejected|absent|cache-only|original-after|verified |complete)' "$b/$arm.log"
done
)
```

Ruff and strict mypy passed on the driver. The focused Rust,
watch, navigation, doctor, server, staging and packaging suite
passed 142 tests with one AnyIO pytest deprecation warning.

No production code, grants or MCP contracts changed. [Cycle 102](NATIVE-0.9-102.md)
consolidated the five installation results and tested a fresh build.
