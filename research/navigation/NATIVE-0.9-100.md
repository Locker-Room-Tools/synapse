# 0.9 cycle 100 · Offline TypeScript and Python delivery

**Keep both complete npm packages, one host Node and independent
selections.** The [installed replay](native100.py) needed no registry
access, npm installation step or package scripts. The smaller layouts
saved 14,148,656 bytes (32.3%) across the two staged directories.
The saving concerns unpacked files only. Both layouts started with
the same two archives.

## Inputs and layouts

The [clean host launcher](host91.sh) installed the [cycle 97 wheel](NATIVE-0.9-97.md)
in two fresh environments on macOS arm64. Each had a fresh home,
36 Python wheels, 67 cached grammars for offline Codex installation
and Node 26.13.0 on PATH. The sandbox denied outbound IP, the
checkout, developer package caches including ~/.npm and writes to
the approved inputs. Node reported an empty global module search
path with `--no-global-search-paths`. The external Node binary
was shared. Each host used its own Synapse data directory.

| Tool | npm archive bytes | Full files | Full bytes | Reduced files | Reduced bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| TypeScript 6.0.3 with calls.cjs | 4,515,854 | 141 | 24,356,597 | 113 | 12,989,292 |
| Pyright 1.1.414 | 4,226,827 | 5,423 | 19,457,120 | 5,419 | 16,675,769 |
| Total | 8,742,681 | 5,564 | 43,813,717 | 5,532 | 29,665,061 |

The [managed directory layout](../../docs/installation.md#optional-tool-directories)
uses the contents of the npm package/ prefix. TypeScript sits one
level below its slot in typescript/ alongside calls.cjs from the
matching source archive. Pyright sits directly in the Python slot.
The replay pins the SHA-256 of both tarballs and the driver.

The smallest tested TypeScript tree retained calls.cjs, package.json,
LICENSE.txt, ThirdPartyNoticeText.txt, lib/typescript.js and
`lib/lib*.d.ts`. The Pyright trial omitted only the four `dist/*.map`
files and retained the entire typeshed fallback. Neither experiment
establishes a minimum or general compatibility. Keep full packages
for now. The trials did not exercise localized diagnostics, external
imports, stack traces or other compiler versions.

## Activation and saves

One host installed TypeScript first and the other installed Pyright
first. Each staged both full packages in v1, then tried reduced
packages in v2 in the same order. These are layout changes at fixed
versions. The [single-writer staging fixture](host88.py) compared
paths, modes and content hashes with a reference inventory derived
from each clean extraction. Each successful activation first verified
a call through the installed server on a separate trusted project.

Removing typescript/lib/typescript.js or dist/pyright-langserver.js
caused all four incomplete upgrades to fail before the probe.
The previous selection, active file inode and inventory survived.
Fresh trusted servers still verified both projects after every
rejection. A successful switch left the peer inventory intact and
its call still worked. See [cycle 89](NATIVE-0.9-89.md) for interruption
and rollback across open sessions.

| Check across two orders | TSX | Python |
| --- | --- | --- |
| Trusted path | render → blue, render.tsx:4 | Start → Leaf, probe.py:3 |
| Untrusted structural path | not-found | found |
| Live saves with fresh verified evidence | 4/4 | 4/4 |
| Live saves with current untrusted source | 4/4 | 4/4 |

Each save replaced the source file while trusted and untrusted
sessions were open. The original handles resolved before and after
the save. The verified path had a new generation, current arithmetic,
the expected provider and version and one backend hop. The untrusted
session polled first after each edit. It saw 3–17 responses marked
`src_stale` without source before the new text arrived (300 ms between
polls). Both hosts ran concurrently. This checks freshness, without
establishing a latency baseline. The public session stayed structural.
Only orient and inspect were listed. Codex configuration and approved
inputs stayed unchanged.

The TSX fixture supplied its own JSX factory and imported a local
TypeScript file. The Python fixture used a single file with a version
matching the server interpreter. Neither required project packages.
Real project declarations and Python environments remain separate
host inputs. No production installer, compiler pin, grant or MCP
contract changed. [Cycle 101](NATIVE-0.9-101.md) checked Rust tool
delivery separately from Cargo dependency state.

## Reproduction

Use the [cycle 99 Python artifacts](NATIVE-0.9-99.md#reproduction),
Python 3.14.4, uv 0.11.6, the cycle 91 local wheel and grammar caches
and the host toolchains used by the shared launcher. Set PREVIOUS to
the retained cycle 97 directory with package/. Both Synapse artifacts
carry the development label 0.8.0. Compare their hashes with cycle 99.

On the preparation machine, npm 11.20.0 had both tarballs but lacked
registry metadata for offline pack. The local recipe uses the cycle
31 and 32 lockfiles to locate and verify the npm cache bytes by
SHA-512. With independently approved archives, replace the first
Python block with copies of typescript-6.0.3.tgz and pyright-1.1.414.tgz
into inputs/. Local digests alone do not authenticate a publisher.
Keep logs under the temporary directory. Node aborted during startup
with stderr redirected into the sandbox-denied checkout in the pilot.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/node100.XXXXXX)
echo "$b"
unset SYNAPSE_TRUSTED_WORKSPACE GOROOT NODE_PATH
shasum -a 256 "$PREVIOUS"/package/*.whl "$PREVIOUS"/package/*.tar.gz
mkdir -p "$b/inputs/wheels"
cp "$PREVIOUS"/package/*.tar.gz "$b/inputs/"
cp "$PREVIOUS"/package/*.whl "$b/inputs/wheels/"
.venv/bin/python - "$b/inputs" "$(npm config get cache)" <<'PY'
import base64, hashlib, json, sys
from pathlib import Path
for package, cycle in (("typescript",31),("pyright",32)):
    lock = Path(f".ai/cycle{cycle}/tools/package-lock.json")
    meta = json.loads(lock.read_bytes())["packages"]["node_modules/"+package]
    archive = Path(sys.argv[1]) / f"{package}-{meta['version']}.tgz"
    digest = base64.b64decode(meta["integrity"].removeprefix("sha512-")).hex()
    source = Path(sys.argv[2]) / "_cacache/content-v2/sha512" / digest[:2] / digest[2:4] / digest[4:]
    archive.write_bytes(source.read_bytes())
    assert "sha512-"+base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode() == meta["integrity"]
    print(archive.name,archive.stat().st_size,meta["integrity"])
PY
uv pip install --offline --link-mode=copy --target "$b/resolved" --python .venv/bin/python "$b"/inputs/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$b/inputs/grammars"
.venv/bin/python -I research/navigation/pack91.py prepare "$b"
mkdir -p "$b/research/navigation"
for name in host57 host60 host88 slots86 native91 native93 native94; do
  cp "research/navigation/$name.py" "$b/research/navigation/"
done
for arm in forward reverse; do
  sh research/navigation/host91.sh "$b" "$arm" native100 > "$b/$arm.log" 2> "$b/$arm.err"
  .venv/bin/python -I research/navigation/pack91.py check "$b"
  grep -E '^(layout|rejected|verified |passed|complete)' "$b/$arm.log"
done
)
```

Ruff and strict mypy passed on the driver. The focused TypeScript,
Pyright, watch, navigation, doctor, server, staging and packaging
suite passed 166 tests with one AnyIO pytest deprecation warning.
