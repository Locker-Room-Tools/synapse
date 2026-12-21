# 0.9 cycle 94 · Mixed repository coverage

**Keep the full offline grammar cache and separate project grants.**
All three real snapshots needed a parser outside the five priority
binaries plus the C# wheel. Explicitly adding the three missing
parsers recovered all 895 supported files. The installed server
then matched the full cache on the selected source and path checks.
The parent could still show a call when the nested Go module no
longer compiled. Only the trusted module verified it after recovery.

## Files and manifests

The [replay](native94.py) pins each tree by relative path and file
digest. Synapse is a Git archive of checkpoint `7e2f74c` through
cycle 63. The tested wheel includes the cycle 92 changes. The other
two inputs are the cached cycle 5 snapshots. Both runs used the
installed crawler and active ignore rules with first-run ignore
bootstrap disabled. No detected source was excluded in these copies.

| Snapshot | Files on disk | Indexed sources by language | Recognized project manifests | Additional parser |
| --- | ---: | --- | --- | --- |
| Synapse | 1,121 | 601 total. Python 581, JavaScript 9, C# 7, Go 3, TypeScript 1 | Nested go.mod and three csproj files | JavaScript, 846,696 bytes |
| pflag v1.0.10 | 88 | 77 total. Go 74, Bash 3 | One root go.mod | Bash, 1,744,296 bytes |
| Serilog 4.2.0 | 282 | 217 total. C# 215, PowerShell 2 | Six nested csproj files | PowerShell, 1,395,360 bytes |

The Synapse projects were under `backends/go`, `backends/roslyn`,
`backends/roslyn-project` and `research/navigation/compilers`.
Serilog had one library project under src and five projects under
test. Manifest counts are separate from source file counts.

1. With exactly the [priority cache](NATIVE-0.9-93.md#cache-size-and-setup),
   each first orientation failed with the missing grammar named in
   the table. The queries targeted Go in the first two projects and
   C# in the third. The workspace check also covers auxiliary scripts.
2. The driver copied just those three binaries from the private inputs
   and retried in the same session. The resulting eight binaries used
   11,106,272 bytes (10.59 MiB). A separate clean installation started
   with 67 binaries totaling 180,148,928 bytes (171.80 MiB). Both
   environments had the C# wheel. Neither run installed grammars
   implicitly.
3. In both runs the stored file paths and languages matched discovery
   exactly. Each stored content hash matched the source bytes. The
   logged inventories, parser diagnostics, selected handles and
   structural outcomes matched across runs. These are navigation
   results. The eight-file cache is specific to these snapshots and
   does not meet the offline agent installer's full-cache requirement.

## Source and call evidence

The driver used exact names and a path scope. It read caller source
on every pair and checked both handles, site and caller excerpt on
every hit. All structural paths reported non-exhaustive coverage
without a traversal limit.

| Structural caller → target | Location | Result |
| --- | --- | --- |
| Synapse load → checkInput | backends/go/main.go:75 | found |
| Synapse missing_grammars → tree_sitter_language_names | src/synapse/core/languages/grammar_install.py:13 | not-found |
| Synapse visit → direct | backends/typescript/calls.cjs:138 | not-found |
| pflag FlagSet.VisitAll → sortFlags | flag.go:312 | found |
| Serilog Parse → Tokenize | src/Serilog/Parsing/MessageTemplateParser.cs:45 | found |

The Python and JavaScript callers contained the invocations. Both
endpoints were indexed and both trees parsed without syntax errors.
The structural graph did not prove these paths. No language backend
was enabled for those requests.

The independent Tree-sitter pass found no error trees in Synapse or
pflag. In Serilog, 17 C# files and `RunPerfTests.ps1` had
`root_node.has_error`. All 18 files were indexed. All 17 C# files
still yielded declarations. The script yielded none. A recovery flag
alone cannot establish that the source fails to compile. In particular,
the Serilog Process handle at line 32 exposed the shared body calling
ConstructProperties. See the [conditional signatures](NATIVE-0.9-46.md)
for how Roslyn selects the active header. Separate source checks also
distinguished Query in Synapse's PointFact.cs and CallFact.cs.

## Nested Go session

An untrusted server handled the three repositories. A second server
had a grant for the exact `backends/go` directory and the
[host-selected SDK](NATIVE-0.9-92.md). Both advertised only orient
and inspect. The two roots supplied distinct handle pairs. Even
through the trusted server, explicitly addressing the parent returned
structural scope. The child reported a go/packages hop at main.go:75,
byte column 15, with a generation and current source.

The driver independently ran `go build -mod=readonly` in the
disposable module at each step. The server used the previously built
host helper throughout.

| First checkInput call in load | Go build | Parent | Trusted module |
| --- | --- | --- | --- |
| Original describe argument | passed | scoped call | verified |
| Undefined missingFlag | failed at the edited site | scoped call with edited source | unavailable in six samples per run |
| Repaired (describe) argument | passed | scoped call with repaired source | verified with a new generation |

After each atomic save both sessions marked old source stale until
the new bytes were visible. During the invalid build, all 12 sampled
verified queries withheld generation, nodes, hops and path source.
Sampling began after structural refresh and the independent build.
This does not measure the earliest withdrawal time. Neither session
needed a restart.

## Limits and next step

The real [Roslyn project](../../backends/roslyn-project/RoslynProject.csproj)
links `../roslyn/PointFact.cs` from outside its project directory.
The root source checks did not grant MSBuild access or establish what
a project-only grant can verify. [Cycle 95](NATIVE-0.9-95.md)
tested that boundary. Keep the [mixed-root decision](NATIVE-0.9-65.md)
and existing routing. This run covered shared polling on macOS
arm64 and fixed symbol pairs. It does not measure general recall,
other platforms or production latency. No product code changed.

## Reproduction

Use the [cycle 93 inputs](NATIVE-0.9-93.md#reproduction), Go 1.26.2
and the cached archives named by the pinned go.sum. The development
wheel again matched the [cycle 92 digest](NATIVE-0.9-92.md#reproduction).
The [launcher](host91.sh) blocks outbound IP and reads of the original
worktrees. Only the test client uses the copied [cycle 93 helpers](native93.py).
The installed servers use the wheel. The inventory and diff stay in
the private directory for inspection.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/mix94.XXXXXX)
logs="$b"
inputs="$b/inputs"
unset GOROOT SYNAPSE_TRUSTED_WORKSPACE
export GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0
export GOVCS='*:off' GONOPROXY=none GOENV=off
mkdir -p "$inputs/wheels"
uv build --offline --wheel --out-dir "$inputs/wheels"
shasum -a 256 "$inputs"/wheels/*.whl
uv pip install --offline --link-mode=copy --target "$b/resolved" --python .venv/bin/python "$inputs"/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$inputs/grammars"
roots="$inputs/roots"
mkdir -p "$roots/synapse" "$inputs/go"
git archive 7e2f74c0783c11e92b8efb7e1f84a8759e25e001 | tar -xf - -C "$roots/synapse"
cp -R .ai/cycle05/roots/pflag@v1.0.10 "$roots/pflag"
cp -R .ai/cycle05/roots/serilog-4.2.0 "$roots/serilog"
(cd "$roots/synapse/backends/go" &&
  go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" -o "$inputs/go/synapse-go" .)
(cd "$b" && printf %s "$(go env GOROOT)" > "$inputs/go/goroot")
cache=$(go env GOMODCACHE)
while read -r mod version digest; do
  case "$version" in */go.mod) continue;; esac
  dir="cache/download/$mod/@v"
  mkdir -p "$inputs/modules/$dir"
  for ext in info mod zip ziphash; do
    cp "$cache/$dir/$version.$ext" "$inputs/modules/$dir/"
  done
done < "$roots/synapse/backends/go/go.sum"
.venv/bin/python -I research/navigation/pack91.py prepare "$b"
mkdir -p "$b/research/navigation"
cp research/navigation/native93.py "$b/research/navigation/"
for arm in priority full; do
  sh research/navigation/host91.sh "$b" "$arm" native94 > "$logs/$arm.log" 2> "$logs/$arm.err" || {
    tail -10 "$logs/$arm.log" | cut -c1-160
    tail -16 "$logs/$arm.err" | cut -c1-205
    exit 1
  }
  grep -E '^(inventory|indexed|declarations|source|structural)' "$logs/$arm.log" > "$logs/$arm.results"
  grep -E '^(cache|missing|verified|withheld|declarations)' "$logs/$arm.log"
done
diff -u "$logs/priority.results" "$logs/full.results"
.venv/bin/python -I research/navigation/pack91.py check "$b"
)
```
