# Native release helpers

The tag workflow tests one native pair on macOS arm64. The Python wheel and sdist
stay in the existing distribution job. Only the GitHub release carries the helper
set. No helper is fetched during indexing. A successful install grants no project
trust. See [offline installation](../docs/installation.md#offline-go-helper) for
project prerequisites and local builds.

## Schema 1

Use the wheel version without the leading `v` for `VERSION`. Keep exactly these
four files together in a private directory.

| File | Contents |
| --- | --- |
| `synapse-helpers-VERSION.json` | UTF-8 manifest with `schema`, `repository`, `workflow`, `tag`, full `commit`, `wheel_version`, `go`, `csharp` and `notices` |
| `synapse-go-VERSION-darwin-arm64-go1.26.2` | Raw executable. `GOOS=darwin`, `GOARCH=arm64`, `Compiler=go1.26.2`, `Protocol=synapse-go/1`, `Workspace=true`. The host must match exactly. The installer records its own SDK location. |
| `synapse-roslyn-VERSION-osx-arm64-net11.0.zip` | All Release files relative to the output root, including BuildHost. `rid=osx-arm64`, `tfm=net11.0`, `tested_sdk=11.0.100`, `protocol=synapse-roslyn/2`, observed assembly `provider`, `entry=RoslynProject.dll`, and `files` keyed by relative POSIX path. The tested SDK identifies the build and smoke environment. |
| `synapse-notices-VERSION.zip` | Synapse MIT terms, Go and linked module licenses, locked NuGet package metadata with copyright and license expressions, and packaged notices. Review redistribution requirements before the first release and on dependency changes. |

Each asset record has `filename`, integer byte `size` and lowercase hex `sha256`.
Each Roslyn file has `size` and `sha256`. Preserve the exact manifest bytes.
The release workflow attests all four files with GitHub build provenance.

## Release pins

Before pinning the plugin wheel, build the helpers twice and compare their
sizes and SHA-256 values. Review changes in the SDKs and dependencies before
updating `src/synapse/cli/backend_release.py`. The client downloads only
the selected asset and checks it against the installed wheel. For local
installs the caller supplies the approved executable or directory.

The release smoke test compares both records with the installed wheel
before PyPI publication. The workflow verifies the manifest attestation
in CI. A mismatch blocks publication. The following procedure is for
maintainers staging the full set offline.

## Verify and stage

Start with the release's trusted source, an independently approved tag and its
full commit ID. Verify provenance on a connected staging machine before taking
the manifest digest offline. A digest supplied alongside an untrusted download
cannot authenticate it. Keep the approved digest separately.

```sh
set -eu
repo=Locker-Room-Tools/synapse
manifest="$ASSETS/synapse-helpers-${TAG#v}.json"
gh attestation verify "$manifest" --repo "$repo" \
  --signer-workflow "$repo/.github/workflows/release.yml" \
  --source-ref "refs/tags/$TAG" --source-digest "$COMMIT"
shasum -a 256 "$manifest"
```

On macOS arm64, use an absolute `ASSETS` directory and the approved
`MANIFEST_SHA256`. Run from the matching source root with Python 3.12 or
newer. Use a fresh private destination. Discard it on any failure.

```sh
set -eu
stage=$(mktemp -d)/verified
python3 -I backends/helper_assets.py verify "$ASSETS" "$TAG" "$COMMIT" "$stage" \
  --sha256 "$MANIFEST_SHA256"
go_sha=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["go"]["sha256"])' \
  "$ASSETS/synapse-helpers-${TAG#v}.json")
synapse backend install go --helper "$stage/synapse-go" --sha256 "$go_sha"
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

The [release workflow](../.github/workflows/release.yml) installs the tagged
wheel into a fresh environment and stages grammars separately. It denies
outbound IP connections during managed installs, local fixture restore and
stdio checks. Both providers must prove a direct cross-file path, reject a
decoy and resolve the call definition before and after a save and restart.
The Go fixture uses explicit type arguments and go.work. The C# fixture uses
ProjectReference. Failed validation blocks PyPI publication. The GitHub job
checks the downloaded helpers against the tested manifest digest and tag
attestation again before attaching them with the source distribution.
