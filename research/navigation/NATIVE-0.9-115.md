# 0.9 cycle 115 · Go helper delivery

**Update the Go helper and the Synapse wheel together.** The
[cycle 114 helper](NATIVE-0.9-114.md) restored compiler evidence for
explicit type arguments. The first installed replay exposed a
second gap in the index. With both fixes a fresh trusted session
verified all three generic calls. No additional MCP tool, workspace
permission or custom Go resolver was needed.

## Why the first installed check failed

The new helper with the [cycle 112 wheel](NATIVE-0.9-112.md) returned
`not-found` with `coverage.unindexed-site` for `(Single[int])()`.
The compiler identified Single, but the syntax query had not captured
a reference at that position. Without an indexed site the binding
step cannot attach the call to its owner. The helper unit test alone
could not detect this failure.

The [Go query](../../src/synapse/queries/go/references.scm) now records
neutral references in ambiguous indexing, type instantiation and
conversion syntax, including one level of parentheses. Tree-sitter
can parse `Identity[int](1)` as a type conversion and `Single[int]()`
as indexing. Only a verified compiler call can promote these new
sites to invocation evidence. A unique-name match remains heuristic.
The [12 regression cases](../../tests/core/indexing/test_go_package.py)
failed to locate the reference before the change. All passed after
it. The packaged query bytes participate in the existing reference
fingerprint. The storage schema and handle format are unchanged.

The test driver also had a timing assumption. While a generation is
pending, the verified scope can be present without provider metadata.
Wait only for `unavailable` or `stale`, reject premature evidence and
check the Go provider and version on the completed response.

## Installed upgrade

Start each installation with a fresh project, no ambient GOROOT and
an approved old helper in v1. Check the exact SDK path in both
`goroot` files. Reject the new binary under the old digest and require
the entire store to remain unchanged. Activate the approved new
binary in v2 with the original MCP process open. Repeat the checks
in that process and in a new one. Check ordered handles, call lines
and source text against the fixture.

| Trusted path | Original session before and after the switch | Fresh session |
| --- | --- | --- |
| Ordinary Start → Leaf | found | found |
| Parenthesized `(Single[int])()` | not-found | found |
| Qualified `pair.Make[int, string]()` | not-found | found |
| Single argument `Identity[int](1)` | not-found | found |
| Dynamic `handlers[i]()` → Leaf | not-found | not-found |
| Conversion `Box[int](1)` → Box | not-found | not-found |
| Endpoint in a Linux-only file | outside-build | outside-build |

The old session kept its generation. The fresh one retained the
same handles and used a different generation. Both reported the
excluded end with zero visits. An in-build miss with no reported
limits remains non-exhaustive. Untrusted sessions verified only
structural evidence for the ordinary call and supplied no path
for the ambiguous single, indexed or conversion probes. Agent
configuration, approved files and the active selection were stable
after the switch. No project dependency archives were downloaded.

## Reproduction

Use macOS arm64, Go 1.26.2, Python 3.14.4, uv 0.11.6 and the
[cycle 98 offline inputs](NATIVE-0.9-98.md#reproduction). Keep all
test directories outside the checkout. Use the actual source tree
of each generation. The [cycle 112 archive](NATIVE-0.9-112.md)
contains the pre-fix Go sources. Build the old executable with the
[trimmed build flags](../../docs/installation.md#offline-go-helper-for-the-development-build)
from that directory. Use the separately built [cycle 114 executable](NATIVE-0.9-114.md#release-boundary)
as the new prebuilt control. The driver checks both hashes before use.

Set `PACKAGE` to the new 0.9.0 rehearsal wheel and source archive
directory, `HISTORICAL` to the old executable and `PREBUILT` to the new
one. Follow the [cycle 98 shell steps](NATIVE-0.9-98.md#reproduction)
with these changes.

1. Copy the old binary to `$root/inputs/historical` for both hosts
   before running `pack91.py prepare`. Only the binary host receives
   the new executable. Only the source host receives the current
   archive and six local Go module files.
2. Include `native98` in the list of research modules copied into
   `$root/research/navigation`. The [build check](native98.py) defaults
   to the original digest. The new driver explicitly passes the
   current digest for the source build.
3. Run each host once in sequence. The [launcher](host91.sh) creates
   a private home, blocks outbound IP and access to the checkout and
   developer caches, verifies the input inventory, installs the wheel
   offline and checks dependencies. The [driver](native115.py) sets
   `GOMAXPROCS=1` and uses a separate build cache for the source arm.

```sh
for arm in binary source; do
  root="$b/$arm"
  taskpolicy -b nice -n 19 sh research/navigation/host91.sh "$root" "$arm" native115
  .venv/bin/python -I research/navigation/pack91.py check "$root"
done
cmp "$b/source/host-source/complete/synapse-go" "$b/binary/inputs/synapse-go"
```

This checks local delivery and pin consistency on one platform.
It does not authenticate a publisher. The [historical missing-file
matrix](NATIVE-0.9-98.md#what-the-host-needs) was not repeated.

## Candidate and release checks

The prebuilt and source arms produced byte-identical Go executables.
The [historical digest](NATIVE-0.9-98.md#installed-verification) still
matched a fresh build of the old sources. Both executables were
4,776,546 bytes. Size and Go version alone cannot distinguish them.

| Artifact | SHA-256 |
| --- | --- |
| Old helper | `40a0bdfd037d5c9415341452f3c231e1d675aa0abc0235789badf4becac3f370` |
| Updated helper | `5db74f8d2f889b212327725d7f24d2f859f03800303c49012943c0e6977c756a` |
| Rehearsal 0.9.0 wheel | `6c4b773ea392c35f6b58c57ea3845f68743fb4d244223425368e0f980bbeb01c` |

The isolated [release rehearsal](NATIVE-0.9-112.md#release-rehearsal)
checked the source inventory, wheel RECORD and plugin pin. Only
`synapse/queries/go/references.scm` and RECORD differed between the
two wheels. Both plugin manifests now use 0.9.4. The Python version
was set to 0.9.0 only in the disposable build. Each host used a fresh
home, so this does not establish replacement of an existing development
runtime with the same version. The installed checks used the CLI
and stdio server. No marketplace publication or live profile update
was performed.

The targeted suite passed 250 tests with one existing AnyIO warning.
Ruff, formatting and strict mypy passed on the changed Python files.
The full suite and plugin client discovery were not repeated.
GitHub returned no push or pull request runs for `7e2f74c`.
The checkout includes unpublished changes. Require checks on the
[actual revision](NATIVE-0.9-112.md#remaining-release-work) before
claiming Ubuntu or Windows coverage.

[Cycle 116](NATIVE-0.9-116.md) checked an
existing index and running watcher across the wheel upgrade.
