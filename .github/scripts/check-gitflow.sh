#!/usr/bin/env bash
set -euo pipefail

check() { bash "$(dirname "$0")/gitflow.sh" "$@"; }
reject() {
  if check "$@" >/dev/null 2>&1; then
    echo "Unexpected success for $*" >&2
    exit 1
  fi
}

check pr dev feat/example fork upstream 1.0.0
check pr dev main upstream upstream 1.0.0
check pr main release/1.0.0 upstream upstream 1.0.0
check pr main hotfix/1.0.1 upstream upstream 1.0.1
check pr release/1.0.0 fix/example upstream upstream 1.0.0rc2
reject pr main dev upstream upstream 1.0.0
reject pr main feat/example upstream upstream 1.0.0
reject pr main release/1.0.0 fork upstream 1.0.0
reject pr main release/1.0.0 upstream upstream 1.0.0rc1
reject pr main release/1.0.2 upstream upstream 1.0.1
reject pr main hotfix/1x0x1 upstream upstream 1.0.1

[[ $(check source v1.0.1) == main ]]
[[ $(check source v1.0.0rc2) == release/1.0.0 ]]
[[ $(check source v0.10.2.dev3) == release/0.10.2 ]]
reject source v1.0
reject source v1.0.0rc
reject source v1.0.0junk
