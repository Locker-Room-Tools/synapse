#!/bin/sh
# Use a private, prefilled wheel directory and parser cache on macOS.
set -eu
umask 077
base=$(cd "$1" && pwd -P)
arm=$2
case "$arm" in fresh|upgrade|project) ;; *) exit 2 ;; esac
uv=$(command -v uv)
py=$(uv python find 3.12)
checkout=$(git rev-parse --show-toplevel)
host="$base/$arm"
home="$host/home"
project="$host/project"
tool="$home/.local/share/uv/tools/locker-room-tools-synapse-mcp"
python="$tool/bin/python"
profile="(version 1)(allow default)
(deny network-outbound (remote ip \"*:*\"))
(deny file-read* (subpath \"$(dirname "$checkout")\") (subpath \"$base/source\") (subpath \"$base/tag\") (subpath \"$base/test\")
 (subpath \"$HOME/.cache/uv\") (subpath \"$HOME/Library/Caches/tree-sitter-language-pack\") (subpath \"$HOME/.local/share/synapse\"))
(deny file-write* (subpath \"$HOME\") (subpath \"$base/inputs\"))"
isolated() {
  /usr/bin/env -i HOME="$home" TMPDIR="$host/tmp" PATH="$home/.local/bin" \
    UV_PYTHON="$py" UV_PYTHON_DOWNLOADS=never UV_CACHE_DIR="$host/uv-cache" \
    UV_OFFLINE=1 UV_NO_INDEX=1 UV_FIND_LINKS="$host/wheels" \
    /usr/bin/sandbox-exec -p "$profile" "$@"
}

mkdir "$host"
mkdir -p "$host/research/navigation"
cp research/navigation/native93.py "$host/research/navigation/"
cp research/navigation/native104.py "$host/"
mkdir -p "$home" "$project" "$host/tmp"
cp -R "$base/inputs/wheels" "$host/wheels"
if test "$arm" != fresh; then
  mv "$host"/wheels/locker*.whl "$host/"
  cp "$base"/old/*.whl "$host/wheels/"
fi
cd "$project"
isolated "$uv" --no-config tool install locker-room-tools-synapse-mcp
isolated "$uv" --no-config pip check --python "$python"
isolated "$home/.local/bin/synapse" --version
cache=$(isolated "$python" -I -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')
case "$cache" in "$home"/*) ;; *) exit 1 ;; esac
mkdir -p "$cache"
cp -R "$base/inputs/grammars/." "$cache/"
mkdir -p "$home/.codex"
echo 'model = "local-test"' >"$home/.codex/config.toml"
echo '# Existing global notes' > "$home/.codex/AGENTS.md"
isolated "$home/.local/bin/synapse" install codex --offline

synapse="$home/.local/bin/synapse"
trap 'isolated "$synapse" watch stop --workspace "$project"' EXIT
if test "$arm" = fresh; then
  isolated "$python" -I -u "$host/native104.py" fresh
  exit
fi
snapshot_agent_files() {
  find .codex "$home/.codex" AGENTS.md -type f -exec shasum -a 256 {} + | sort
}
if test "$arm" = upgrade; then
  isolated "$python" -I -u "$host/native104.py" before
else
  mkdir .codex
  echo 'model = "local-project"' > .codex/config.toml
  echo '# Existing project rules' > AGENTS.md
  echo 'def hello(): return 42' > demo.py
  isolated "$synapse" setup codex --offline --path .
  printf '\n## Personal notes\nKeep this.\n' >> AGENTS.md
  printf '\n## Personal notes\nKeep this.\n' >> "$home/.codex/AGENTS.md"
  echo 'Keep this.' > "$home/.codex/skills/synapse-code-context/extra.txt"
  snapshot_agent_files > "$host/before"
fi
mv "$host"/locker*.whl "$host/wheels/"
isolated "$uv" --no-config tool upgrade locker-room-tools-synapse-mcp
isolated "$uv" --no-config pip check --python "$python"
if test "$arm" = upgrade; then
  isolated "$python" -I -u "$host/native104.py" after
  cmp "$host/before.json" "$host/after.json"
  exit
fi
snapshot_agent_files | cmp - "$host/before"
isolated "$synapse" doctor --agent codex --scope project
isolated "$synapse" doctor --agent codex --scope user
isolated "$synapse" install codex --offline
isolated "$synapse" mcp install codex --workspace . --print
isolated "$synapse" mcp install codex --workspace . --dry-run > "$host/mcp.log"
grep -F 'MCP config unchanged:' "$host/mcp.log"
isolated "$synapse" setup codex --offline --path . --dry-run > "$host/preview.log"
grep -F "MCP config: $project/.codex/config.toml (unchanged)" "$host/preview.log"
snapshot_agent_files | cmp - "$host/before"
isolated "$synapse" setup codex --offline --path . > "$host/retry.log"
grep -F "MCP config: $project/.codex/config.toml (unchanged)" "$host/retry.log"
snapshot_agent_files | cmp - "$host/before"
isolated "$python" -m synapse setup codex --offline --path .
snapshot_agent_files | cmp - "$host/before"
