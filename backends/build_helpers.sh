#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
trap 'rm -rf "$work"' EXIT
test "$(uname -sm)" = "Darwin arm64"
unset GOROOT
export GOENV=off GOWORK=off GOTOOLCHAIN=local CGO_ENABLED=0
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
test "$(go env GOVERSION)" = go1.26.2
test "$(dotnet --version)" = 11.0.100
DOTNET_CLI_UI_LANGUAGE=en-US dotnet --info | grep -E '^[[:space:]]*RID:[[:space:]]+osx-arm64$'
mkdir -p "$work"/{go,roslyn,roslyn-project,notices}
cp go/{go.mod,go.sum,*.go} "$work/go/"
cp roslyn/PointFact.cs "$work/roslyn/"
cp roslyn-project/{*.cs,RoslynProject.csproj} "$work/roslyn-project/"
cp roslyn-release.lock.json "$work/roslyn-project/packages.lock.json"
(
  cd "$work/go"
  go test -mod=readonly ./...
  go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$work/synapse-go" .
  sdk=$(go env GOROOT)
  if [[ ! -f "$sdk/LICENSE" ]]; then sdk="$sdk/.."; fi
  cp "$sdk/LICENSE" "$work/notices/Go-LICENSE"
  for module in mod sync tools; do
    dir=$(go list -mod=readonly -m -f '{{.Dir}}' "golang.org/x/$module")
    cp "$dir/LICENSE" "$work/notices/$module-LICENSE"
  done
)
export NUGET_PACKAGES="${NUGET_PACKAGES:-$work/packages}"
dotnet build "$work/roslyn-project" -c Release -p:RestoreLockedMode=true \
  --artifacts-path "$work/out" -p:UseSharedCompilation=false "-p:PathMap=$work=/_" -warnaserror
python3 -I helper_assets.py build "$@" "$work"
