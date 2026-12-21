# 0.9 cycle 98 · Go delivery from release artifacts

**An approved platform executable and a matching host SDK were
sufficient for the test module.** A second clean installation rebuilt
the same executable from the source distribution using six local
dependency files. The [host recipe](../../docs/installation.md#offline-go-helper-for-the-development-build)
keeps provisioning independent of agent configuration and workspace
trust. The wheel still ships without the optional helper.

## What the host needs

The [cycle 97 failure](NATIVE-0.9-97.md#release-decision) occurred
while building the helper. In each fresh home, the SDK first built
the dependency-free probe module with the network disabled. That
success alone says nothing about the helper's dependencies.

| Additional host input | Prebuilt | Source build |
| --- | ---: | ---: |
| Approved darwin/arm64 executable | 4,776,546 bytes | Built locally |
| Matching source distribution | None | 2,132,175 bytes |
| Local file proxy | None | 6 files, 3,134,279 bytes |
| SDK | Go 1.26.2 | Go 1.26.2 |

The builder used only main.go, go.mod and go.sum from the archive's
backends/go directory. Three pinned modules required both `.mod` and
`.zip` under `golang.org/x/<module>/@v/`.

| Module | Version | Removing .mod | Removing .zip |
| --- | --- | --- | --- |
| tools | v0.53.0 | Build failed | Build failed |
| mod | v0.43.0 | Build failed | Build failed |
| sync | v0.25.0 | Build failed | Build failed |

Each omission used fresh module and build caches, named the missing
file in the error and produced no binary. The empty proxy control
reproduced the x/tools failure. The original source files retained
their hashes and modes. The build needed neither `.info` files nor
the indirect go-cmp module. These findings apply to this executable
and SDK. Running dependency tests or changing the Go version may
require different inputs. Project dependencies remain separate.

## Installed verification

The [driver](native98.py) used the [isolated launcher](host91.sh)
with an empty home, a new virtual environment, a private data store,
no ambient GOROOT and no outbound IP. The launcher blocks reads of
the original checkout and developer caches, including the default
macOS Go caches. The builder prepared each input inventory outside
the sandbox. The binary installation received no proxy or source
distribution. The source installation received no prebuilt helper.
Both used the same 36 wheels and 67 cached grammars for offline
Codex setup. Only the test process imported the copied research code.

The [staging experiment](host84.py) checked the expected executable
digest, [SDK identity](host85.py) and a disposable package description
before selecting v1. The target host wrote the absolute SDK path into
`goroot` without a newline. Both paths produced the same SHA-256
`40a0bdfd037d5c9415341452f3c231e1d675aa0abc0235789badf4becac3f370`.
The documented shell build independently reproduced the executable
and SDK record byte for byte.

| Ordered check per installation | Observed outcome |
| --- | --- |
| No grant, before staging | Structural Start → Leaf at probe.go line 3 |
| No grant, v1 active | Same structural path and handles |
| Grant for the test module | Verified direct call via go/packages |
| Stage 64 bytes of the approved binary as v2 | Rejected before execution. No v2 published |
| Source build failures in the source arm | Active pointer and v1 inventory unchanged |
| New trusted session and edit from Leaf() + 0 to Leaf() + 1 | Original call verified, then edited source and a fresh verified generation |

All eight sessions listed only orient and inspect. Config bytes stayed
unchanged across staging, failure and recovery. No module archives
appeared in either runtime module cache. This is a private single-writer
test against a previously recorded digest. It does not establish
publisher provenance, cross-platform parity or safe concurrent updates.
No production logic, tool description or automatic download changed.

[Cycle 99](NATIVE-0.9-99.md) compared
prebuilt Roslyn output with a clean build using local NuGet packages.

## Reproduction

Use macOS arm64, Python 3.14.4, uv 0.11.6, Go 1.26.2 and the
[cycle 91 offline inputs](NATIVE-0.9-91.md#inputs-and-host).
The builder needs the three pinned modules in its Go download cache.
Set PACKAGE to a directory with the matching wheel and sdist and
PREBUILT to the independently approved trimmed executable. The run
used the [cycle 97 package](NATIVE-0.9-97.md#reproduction) and its
[portable Go control](NATIVE-0.9-92.md#reproduction). Both Python
artifacts carry development version 0.8.0. Their SHA-256 digests were
`26597f4ec9682e7943e67d9ae34b38172c54d6962a68c81c8737d950e97a4613`
for the wheel and
`9f260007642df036333539632b928d37a3cca4f628d60ff2ae34705d36c01238`
for the archive. Check the inputs against your approved records before
running the fixture. The command leaves the private directories for
inspection.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/go98.XXXXXX)
echo "$b"
unset GOROOT SYNAPSE_TRUSTED_WORKSPACE
export GOENV=off GOWORK=off GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local
export CGO_ENABLED=0 GOVCS='*:off' GONOPROXY=none
shasum -a 256 "$PACKAGE"/*.whl "$PACKAGE"/*.tar.gz "$PREBUILT"
mkdir -p "$b/source/inputs/wheels" "$b/binary/inputs/wheels"
cp "$PACKAGE"/*.tar.gz "$b/source/inputs/"
cp "$PREBUILT" "$b/binary/inputs/synapse-go"
mirror="$b/source/inputs/proxy"
cache=$(go env GOMODCACHE)
for mod in tools/@v/v0.53.0 mod/@v/v0.43.0 sync/@v/v0.25.0; do
  dir=golang.org/x/$mod
  mkdir -p "$mirror/${dir%/*}"
  for ext in mod zip; do
    cp "$cache/cache/download/$dir.$ext" "$mirror/$dir.$ext"
  done
done
for arm in binary source; do
  root="$b/$arm"
  cp "$PACKAGE"/*.whl "$root/inputs/wheels/"
  uv pip install --offline --link-mode=copy --target "$root/resolved" --python .venv/bin/python "$root"/inputs/wheels/*.whl
  cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$root/inputs/grammars"
  .venv/bin/python -I research/navigation/pack91.py prepare "$root"
  mkdir -p "$root/research/navigation"
  for name in host57 host60 host84 host85 slots86 native91 native93 native94; do
    cp "research/navigation/$name.py" "$root/research/navigation/"
  done
done
for arm in binary source; do
  root="$b/$arm"
  sh research/navigation/host91.sh "$root" "$arm" native98 > "$root/run.log" 2> "$root/run.err"
  .venv/bin/python -I research/navigation/pack91.py check "$root"
  grep -E '^(built|path|rejected|retained)' "$root/run.log"
done
)
```

Ruff and strict mypy passed on the driver. The launcher passed
`sh -n`. The focused Go, watch, navigation, doctor, server, staging
and packaging run passed 153 tests with one AnyIO pytest deprecation
warning.
