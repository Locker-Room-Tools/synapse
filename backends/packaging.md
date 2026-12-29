# Native release helpers

The tag workflow builds and tests a Go and Roslyn pair on each of Linux
x86_64, macOS arm64 and Windows x64. Only the GitHub release carries the helper
sets. The Python wheel and sdist stay in the existing distribution job.
No helper is fetched during indexing. A successful install grants no project
trust. See [offline installation](../docs/installation.md#offline-go-helper) for
project prerequisites and local builds.

## Windows x64 preflight

The Windows pull request workflow checks NTFS directory identity and access in
a temporary tree under a disposable standard user profile. It creates and
revokes approvals inside that tree using the installed CLI. A separate job
compares two native builds, verifies the manifest and exercises both local
and by-name installation with the built files. It checks navigation after a
restart and structural fallback after revocation. Public downloads and
attestations require a release.

## Schema 1

Use the wheel version without the leading `v` for `VERSION`. Keep exactly these
four files for **one** target together in a private directory. The macOS
manifest and notices keep their original names.

| Host | `TARGET` | `RID` | `SUFFIX` |
| --- | --- | --- | --- |
| Windows x64 | `windows-amd64` | `win-x64` | `-windows-amd64` |
| Linux x86_64 | `linux-amd64` | `linux-x64` | `-linux-amd64` |
| macOS arm64 | `darwin-arm64` | `osx-arm64` | empty |

| File | Contents |
| --- | --- |
| `synapse-helpers-${VERSION}${SUFFIX}.json` | UTF-8 manifest with `schema`, `repository`, `workflow`, `tag`, full `commit`, `wheel_version`, `go`, `csharp` and `notices` |
| `synapse-go-${VERSION}-${TARGET}-go1.26.2` | Raw executable. Append `.exe` on Windows. `GOOS` and `GOARCH` match the two parts of `TARGET`. `Compiler=go1.26.2`, `Protocol=synapse-go/1`, `Workspace=true`. The installer records its own SDK location. |
| `synapse-roslyn-${VERSION}-${RID}-net11.0.zip` | All Release files relative to the output root, including BuildHost. Matching `rid`, `tfm=net11.0`, `tested_sdk=11.0.100`, `protocol=synapse-roslyn/2`, observed assembly `provider`, `entry=RoslynProject.dll`, and `files` keyed by relative POSIX path. |
| `synapse-notices-${VERSION}${SUFFIX}.zip` | Synapse MIT terms, Go and linked module licenses, locked NuGet package metadata with copyright and license expressions, and packaged notices. Review redistribution requirements before the first release and on dependency changes. |

Each asset record has `filename`, integer byte `size` and lowercase hex `sha256`.
Each Roslyn file has `size` and `sha256`. Preserve the exact manifest bytes.
The release workflow attests all four files with GitHub build provenance.

## Release pins

Before pinning the plugin wheel, build the helpers twice on each host and
compare their sizes and SHA-256 values. Review SDK and dependency changes
before updating `src/synapse/cli/backend_release.py`. The client downloads only
the selected asset and checks it against the installed wheel. For local
installs the caller supplies the approved executable or directory.

Each platform's smoke test compares both records with the installed wheel
before PyPI publication. The workflow verifies the manifest attestation
in CI. A mismatch blocks publication. The following procedure is for
maintainers staging the full set offline.

## Verify and stage

Start with the release's trusted source, an independently approved tag and its
full commit ID. Verify provenance on a connected staging machine before taking
the manifest digest offline. A digest supplied alongside an untrusted download
cannot authenticate it. Keep the approved digest separately. Set
`TARGET` from the table and `ASSETS` to an absolute directory for that target.

```sh
set -eu
repo=Locker-Room-Tools/synapse
case "$TARGET" in
  darwin-arm64) SUFFIX="" ;;
  linux-amd64|windows-amd64) SUFFIX="-$TARGET" ;;
  *) exit 1 ;;
esac
manifest="$ASSETS/synapse-helpers-${TAG#v}${SUFFIX}.json"
gh attestation verify "$manifest" --repo "$repo" \
  --signer-workflow "$repo/.github/workflows/release.yml" \
  --source-ref "refs/tags/$TAG" --source-digest "$COMMIT"
shasum -a 256 "$manifest"
```

On the matching host, use the same variables and the approved
`MANIFEST_SHA256`. Run from the matching source root with Python 3.12 or
newer. Use a fresh private destination. Discard it on any failure.

```sh
set -eu
stage=$(mktemp -d)/verified
python3 -I backends/helper_assets.py verify "$ASSETS" "$TAG" "$COMMIT" "$stage" \
  --target "$TARGET" --sha256 "$MANIFEST_SHA256"
go_sha=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["go"]["sha256"])' \
  "$manifest")
exe=""
if [ "$TARGET" = windows-amd64 ]; then exe=".exe"; fi
synapse backend install go --helper "$stage/synapse-go$exe" --sha256 "$go_sha"
synapse backend install csharp --package "$stage/roslyn"
```

The verifier executes neither helper. It checks the source identity, exact
asset set, byte lengths and hashes, then validates archive names, regular file
types, uniqueness and inventory during extraction. The CLI separately checks
the installed SDK, protocols and runtime dependencies before activation.

## Release gate

Run `bash backends/build_helpers.sh "$OUTPUT" "$TAG" "$COMMIT"` from matching
source with a new absolute output path and the SDKs above. The build uses
`go.sum` and a release-only NuGet lock copied into temporary sources. For a
local mirror set `GOPROXY` and MSBuild `RestoreSources` before building.
Local labels and digests alone do not establish provenance.

The [Linux preflight](../.github/workflows/linux-helpers.yml) runs the shared
helper check on relevant pull requests. It exercises both offline inputs and
by-name installation with the built files substituted for HTTPS responses.
After revocation and restart, structural inspection must still work and the
server must stop advertising definition mode.

The [release workflow](../.github/workflows/release.yml) installs the tagged
wheel into a fresh environment and stages grammars separately. On Linux and
macOS it denies outbound IP connections during managed installs, local fixture
restore and stdio checks. On Windows it exercises the same smoke checks with
local assets and Go module downloads disabled. Both providers must prove a
direct cross-file path, reject a decoy and resolve the call definition before
and after a save and restart. The Go fixture uses explicit type arguments
and go.work. The C# fixture uses ProjectReference. Failed validation blocks
PyPI publication. The GitHub job rechecks each target against its tested
manifest digest and tag attestation before attaching all three sets with the
source distribution.
