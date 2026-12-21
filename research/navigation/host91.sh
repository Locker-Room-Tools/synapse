#!/bin/sh
# Launch only the installed software and a standalone black-box client on macOS.
set -eu
umask 077
base=$(cd "$1" && pwd -P)
host="$base/host-$2"
mkdir "$host"
mkdir "$host/home" "$host/tmp"
python=$(.venv/bin/python -c 'import sys; print(sys._base_executable)')
uv=$(command -v uv)
rust=$(rustc --print sysroot)
node=$(dirname "$(command -v node)")
dotnet=$(dirname "$(command -v dotnet)")
go=$(dirname "$(command -v go)")
checkout=$(git rev-parse --show-toplevel)
driver=${3:-native91}
cp research/navigation/pack91.py "research/navigation/$driver.py" "$base/"
profile="(version 1)(allow default)
(deny network-outbound (remote ip \"*:*\"))
(deny file-read* (subpath \"$(dirname "$checkout")\")
 (subpath \"$base/resolved\") (subpath \"$base/out\")
 (subpath \"$HOME/.cache/uv\") (subpath \"$HOME/.cargo/registry\")
 (subpath \"$HOME/.npm\")
 (subpath \"$HOME/go/pkg/mod\") (subpath \"$HOME/Library/Caches/go-build\")
 (subpath \"$HOME/.nuget/packages\") (subpath \"$HOME/.local/share/synapse\")
 (subpath \"$HOME/Library/Caches/tree-sitter-language-pack\"))
(deny file-write* (subpath \"$HOME\") (subpath \"$base/inputs\") (literal \"$base/approved.json\"))"
cd "$host"
exec /usr/bin/env -i HOME="$host/home" TMPDIR="$host/tmp" \
  PATH="$host/venv/bin:$node:$dotnet:$rust/bin:$go:/usr/bin:/bin:/usr/sbin:/sbin" \
  CODEX_HOME="$host/home/.codex" UV_CACHE_DIR="$host/uv-cache" \
  DOTNET_ROOT="$dotnet" DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 \
  DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1 MSBUILDDISABLENODEREUSE=1 \
  GOENV=off GOWORK=off GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local \
  CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0 CARGO_BUILD_JOBS=4 \
  SYNAPSE_DATA_DIR="$host/data" SYNAPSE_SHARED_WATCH=1 SYNAPSE_NO_IGNORE_BOOTSTRAP=1 \
  /usr/bin/sandbox-exec -p "$profile" /bin/sh -eu -c '
    base=$1 python=$2 uv=$3 rust=$4 checkout=$5
    "$python" -I -c "import pathlib,sys; pathlib.Path(sys.argv[1]).read_bytes()" "$checkout/AGENTS.md" 2> denied.log && exit 1
    grep -q PermissionError denied.log
    "$python" -I "$base/pack91.py" check "$base"
    "$uv" --offline --no-config venv --python "$python" venv
    "$uv" --offline --no-config pip install --no-index --find-links "$base/inputs/wheels" --python venv/bin/python locker-room-tools-synapse-mcp
    "$uv" --offline --no-config pip check --python venv/bin/python
    if [ -d "$base/inputs/previous" ]; then
      "$uv" --offline --no-config venv --python "$python" previous
      "$uv" --offline --no-config pip install --no-index --find-links "$base/inputs/wheels" --python previous/bin/python "$base"/inputs/previous/*.whl
      "$uv" --offline --no-config pip check --python previous/bin/python
    fi
    export DYLD_LIBRARY_PATH="$rust/lib"
    exec venv/bin/python -I -u "$base/$6.py" "$base/inputs" "$7"
  ' sh "$base" "$python" "$uv" "$rust" "$checkout" "$driver" "$2"
