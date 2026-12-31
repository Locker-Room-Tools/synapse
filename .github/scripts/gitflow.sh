#!/usr/bin/env bash
set -euo pipefail

fail() { echo "::error::$1" >&2; exit 1; }

version='(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'
case "$1" in
  pr)
    base=$2 head=$3
    if [[ $base == main ]]; then
      [[ $4 == "$5" ]] || fail 'Promote only branches from this repository.'
      [[ $head =~ ^(release|hotfix)/$version$ ]] || fail 'Target dev. Only release/X.Y.Z and hotfix/X.Y.Z branches target main.'
      [[ ${head#*/} == "$6" ]] || fail 'Finalize the matching stable package version before merging to main.'
    fi
    ;;
  source)
    if [[ $2 =~ ^v$version$ ]]; then
      echo main
    elif [[ $2 =~ ^v($version)(a|b|rc|\.dev)[0-9]+$ ]]; then
      echo "release/${BASH_REMATCH[1]}"
    else
      fail 'Expected a stable version tag or a Python pre-release tag.'
    fi
    ;;
  *) fail 'Unknown GitFlow check.' ;;
esac
