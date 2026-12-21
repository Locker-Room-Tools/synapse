# 0.9 cycle 92 · Managed Go SDK selection

**A portable helper now works without setting GOROOT on the MCP
server.** The host can place a [goroot file](../../docs/installation.md#optional-go-sdk-path)
in the selected Go directory. Only a trusted Go workspace reads it.
A missing record retains the previous lookup, including its limitations.
A present but invalid record leaves the workspace structural.

## Installed results

The [replay](native92.py) exercised two unpatched development wheels
on macOS arm64 with Python 3.14.4 and Go 1.26.2. Both used the same
one-file module and a host store outside the checkout. The [staging
process](host84.py) tested a disposable module before activation.
The first helper was built locally without trimming. The second used
`-trimpath` and the absolute path of the external host SDK in v2.

| Trusted launch | Server GOROOT | Observed Start → Leaf |
| --- | --- | --- |
| New server, fixed helper then managed v1 without a record | unset | Both verified the call and edit |
| Previous server, portable v2 with a record | unset | All six samples unavailable |
| New server, same v2 | unset | Verified the call and edit |
| New server, same v2, then restart | nonexistent path | Both verified the call and edit |
| Previous server, same v2 | correct | Verified the call and edit |
| New server, copy of v2 without a record | correct | Verified the call and edit |
| New server, copies of v2 with a relative path or the project root | correct | Both stayed structural |
| New server, rollback to v1 then reactivate v2 | unset | Both verified the call and edit |

Each row included a matching untrusted control for each launch.
All 24 sessions listed only orient and inspect. All 12 untrusted
controls found the structural path. Each of the nine positive
trusted launches returned a new generation and the edited source
after saving `Leaf() + 1`. The two rejected records preserved the
structural path despite a usable ambient SDK. Fixed, v1 and v2 file
inventories matched their original contents and modes at the end.

All 24 doctor checks agreed with the respective server handshake.
The old server advertised support even in the failing unset case.
When old and new servers coexist, keep supplying GOROOT to old
processes that use portable helpers. See the [upgrade order](NATIVE-0.9-87.md#upgrade-order).

The [offline rehearsal](NATIVE-0.9-91.md#reproduction) also passed
again with the new wheel. Its 21 sessions verified all five families
with their host prerequisites. The legacy portable Go case without a
record still returned unavailable until the server received GOROOT.

## Selection checks

The [selector](../../src/synapse/core/watch/project.py) reads the
record after the workspace grant, manifest and active directory
checks. It checks the external SDK's Go driver, compiler and runtime
source. An offline probe of the absolute Go executable must report
the same host OS, architecture and compiler version as the helper.
The [producer](../../src/synapse/core/semantics/go.py) passes the
selected GOROOT to both description and export. The parent process
keeps its environment.

[Selection tests](../../tests/core/watch/test_project.py) include
linked and malformed records, a FIFO, project paths including a case
alias, missing runtime or compiler, and mismatched identity fields.
[Producer tests](../../tests/core/semantics/test_go.py) check both
subprocess environments. Host approval and SDK stability remain
necessary. Startup checks do not verify every SDK file. The replay
used one real SDK. Version mismatches used test doubles. Linux and
Windows were not exercised.

The [grammar comparison](NATIVE-0.9-93.md) measured how much of the
offline grammar cache each stage needs.

## Reproduction

Use the local caches and tools from [cycle 91](NATIVE-0.9-91.md),
plus the cached tiktoken dependency. Set `OLD_WHEEL` to an archived
copy of the cycle 91 development wheel. Both wheels still carry the
0.8.0 package version. The cycle 92 wheel had SHA-256
`3651fa080cbd34e41ef111ca1ee96195f4d28901b2e6c9776328bc2f8dc5ae8c`.
Only project.py, go.py, process.py and RECORD changed in the archive.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/go92.XXXXXX)
unset GOROOT SYNAPSE_TRUSTED_WORKSPACE
export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0
export GOVCS='*:off' GONOPROXY=none GOENV=off
mkdir "$b/artifacts"
(cd backends/go
 go build -mod=readonly -buildvcs=false -o "$b/artifacts/first" .
 go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$b/artifacts/second" .)
(cd "$b/artifacts" && shasum -a 256 first second > "$b/approved")
(cd "$b" && go env GOROOT > sdk)
cat "$b/approved" "$b/sdk"
echo "5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787  $OLD_WHEEL" | shasum -a 256 -c -
uv venv --offline --python .venv/bin/python "$b/old-server"
uv pip install --offline --link-mode=copy --python "$b/old-server/bin/python" "$OLD_WHEEL"
label=new
uv build --offline --wheel --out-dir "$b/$label"
shasum -a 256 "$b/$label"/*.whl
uv venv --offline --python .venv/bin/python "$b/$label-server"
uv pip install --offline --link-mode=copy --python "$b/$label-server/bin/python" "$b/$label"/*.whl
uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native92 "$b"
)
```
