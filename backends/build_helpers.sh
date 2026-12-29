#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
trap 'rm -rf "$work"' EXIT
source_root=$work
exe=
python=python3
case "$(uname -sm)" in
  "Darwin arm64") target=darwin-arm64; rid=osx-arm64 ;;
  "Linux x86_64") target=linux-amd64; rid=linux-x64 ;;
  MINGW*_NT*" x86_64")
    target=windows-amd64
    rid=win-x64
    exe=.exe
    python=python
    source_root=$(cygpath -w "$work")
    export MSYS2_ARG_CONV_EXCL="-p:PathMap="
    work=$(cygpath -m "$work")
    ;;
  *) echo "Unsupported helper build host" >&2; exit 1 ;;
esac
unset GOROOT GOOS GOARCH GOAMD64 GOARM64 GOFLAGS
export GOENV=off GOWORK=off GOTOOLCHAIN=local CGO_ENABLED=0
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
test "$(go env GOHOSTOS | tr -d '\r')-$(go env GOHOSTARCH | tr -d '\r')" = "$target"
test "$(go env GOVERSION | tr -d '\r')" = go1.26.2
test "$(dotnet --version | tr -d '\r')" = 11.0.100
DOTNET_CLI_UI_LANGUAGE=en-US dotnet --info | tr -d '\r' | grep -E "^[[:space:]]*RID:[[:space:]]+$rid$"
mkdir -p "$work"/{go,roslyn,roslyn-project,notices}
cp go/{go.mod,go.sum,*.go} "$work/go/"
cp roslyn/PointFact.cs "$work/roslyn/"
cp roslyn-project/{*.cs,RoslynProject.csproj} "$work/roslyn-project/"
cp roslyn-release.lock.json "$work/roslyn-project/packages.lock.json"
(
  cd "$work/go"
  go test -mod=readonly ./...
  go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$work/synapse-go$exe" .
  sdk=$(go env GOROOT | tr -d '\r')
  if [[ ! -f "$sdk/LICENSE" ]]; then sdk="$sdk/.."; fi
  cp "$sdk/LICENSE" "$work/notices/Go-LICENSE"
  for module in mod sync tools; do
    dir=$(go list -mod=readonly -m -f '{{.Dir}}' "golang.org/x/$module" | tr -d '\r')
    cp "$dir/LICENSE" "$work/notices/$module-LICENSE"
  done
)
export NUGET_PACKAGES="${NUGET_PACKAGES:-$work/packages}"
dotnet build "$work/roslyn-project" -c Release -p:RestoreLockedMode=true \
  --artifacts-path "$work/out" -p:UseSharedCompilation=false "-p:PathMap=$source_root=/_" -warnaserror
"$python" -I helper_assets.py build "$@" "$work" --target "$target"
