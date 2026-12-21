# 0.9 cycle 9 · Which semantic evidence can we trust?

2026-12-14 · macOS arm64 · v0.8.0 (`99a123c`) navigation on frozen
indexes. [Initial comparison and crate versions](NATIVE-BACKENDS.md).

**Continue with native analyzers behind the Python boundary. Keep
structural navigation available.** The Rust export recovered many
call paths. A unique local handle and even two active declarations
still allow a call in an inactive branch. Keep these imports offline.
No MCP, index schema, runtime dependency or release change.

## Independent Rust labels

Rebuilt all 20 structural indexes, regenerated both SCIP samples with
rust-analyzer 1.92.0 and compared all original rustc 1.92.0 rows.
Both filtered position sets reproduced exactly. The original 12 crates
gave 319 structural, 1,795 filtered export and 1,824 union matches
out of 2,502 comparable sites. The next eight gave 25, 337 and 337
out of 360. Losing 29 good structural matches would be avoidable.
Keep trait items and possible implementations separate. The original
filter excluded the 70 implementation disagreements and 187 external
control hits described in the [initial audit](NATIVE-BACKENDS.md#where-the-naive-join-fails).

The remaining **1,073** filtered proposals had 903 missing site labels
and 170 missing caller labels. Rechecked exact source positions against
Cargo using the published manifests. Each row below counts a site once.

| First supporting configuration or reason to withhold | Sites |
| --- | ---: |
| Host default library | 3 |
| Host unit tests, no matching library build in the host matrix | 765 |
| hashbrown with rayon | 1 |
| memchr on x86_64-pc-windows-gnu | 2 |
| memchr on wasm32-unknown-unknown with simd128 | 1 |
| Enclosing closure | 190 |
| Constant initializer | 107 |
| Static initializer | 4 |

For **772** the compiler confirmed both endpoints in at least one
configuration. Only three of those matched the host default library.
For **301** the target matched but the owner was a closure or initializer.
The AST owner split agreed with the independent compiler owner check.
Attaching those calls to the surrounding function can create shortcuts.

77/80 host builds supplied labels (library and unit test, each with
defaults on and off). Three no-default test builds failed, in hashbrown
(AllocError), httparse (format!) and percent-encoding (alloc types).
All three targeted extra builds succeeded. A missing label cannot
establish inactivity. Quarantined 50 repeated macro positions counted
across builds, none among the 3,205. The checker accepts a test name
suffix `#1` only with matching kind, file and declaration bounds.
For 11 `Type::<T>::new` sites the compiler span started at the type.
The checker joins that same-line prefix and still checks both endpoints.

## What changes with the actual manifest?

Kept the 3,205 positions fixed. Re-exported all crates with the published
manifests, then checked both exports against the default host library.

| Export | Matched pair | Different target | No function owner | No site label |
| --- | ---: | ---: | ---: | ---: |
| Minimal manifest | 2,131 | 3 | 171 | 900 |
| Published manifest | 2,134 | 0 | 171 | 900 |

Only three targets changed. In httparse at `src/lib.rs` lines 913,
1141 and 1201 the published build selected NEON over SWAR. Both
declarations exist. Four other sites have active endpoints but no
active host call at the position. Three are architecture-specific
branches of memchr and one is gated by `not(feature = "std")` in
foldhash. **Check the site as well as both endpoints.**

Outside the filtered set, both exports still map bytes `src/bytes.rs`
lines 1002, 1197 and 1274 to `ptr_map` at 1590 under `cfg(miri)`.
rustc selects 1601. The replay asserts these conflicts. A real manifest
alone cannot authorize a destination. Duplicate provider symbols and
multiple local matches must remain ambiguous. This comparison says
nothing about new positions unique to the second export.

## Path replay

[Private SQLite copies](paths09.py) use the original compiler profiles
and minimal exports to preserve the original question set. These are
separate from the published-manifest check above. Use the same
[cycle 52 questions](flows52.py) throughout. Orient by endpoint names,
retry missing handles with a file scope, request a path and inspect the
endpoints after a miss. Verify each returned hop against the compiler's
caller, target, file and line. The export arm suppresses existing
trusted invocation edges, then uses the filtered proposals. The union
preserves trusted calls (zero conflicting replacements). The final arm
also requires an immediately enclosing function for each imported call.
No compiler answer labels enter that rule.

| Crates | Graph | Verified | Unsupported returned paths | Calls | Reply tokens | Replay s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 12 · 2,446 pairs | Structural | 19 | 0 | 7,660 | 6,815,514 | 14.83 |
| | Filtered SCIP | 1,185 | 29 | 6,423 | 4,849,083 | 14.88 |
| | Union | 1,201 | 29 | 6,405 | 4,821,125 | 14.77 |
| | Union with owner check | 1,226 | 3 | 6,404 | 4,816,443 | 13.41 |
| 8 · 66 pairs | Structural | 2 | 0 | 196 | 145,058 | 0.33 |
| | Filtered SCIP | 53 | 4 | 141 | 66,556 | 0.23 |
| | Union | 53 | 4 | 141 | 66,556 | 0.22 |
| | Union with owner check | 57 | 0 | 141 | 66,554 | 0.25 |

Seven original pairs lacked endpoints in every arm. Remaining unanswered
pairs returned no path. The owner check recovered 29 verified routes and
turned one unsupported answer into a miss. All three residual failures
pass through `memchr/src/memmem/searcher.rs:80` on x86_64. The active
aarch64 site is 135. The endpoint pair itself is valid. These are positive
cross-file questions only and 1,206 come from hashbrown. The single
replay times include tokenization and omit indexing and import.

## Blinded agent diagnostic

Fixed [questions and ordered sites](../benchmarks/native09.py) with
supplied endpoint handles. Three examples of newly recovered paths and
one known configuration risk were deliberately selected after replay.
Two fresh `gpt-6.2-sol` high sessions solved 1–4 in order with opposite
alternating assignment. One pair per question, up to six follow-ups.
Both confirmed complete unfiltered setup. All tool replies replayed
byte for byte. `gpt-6.1-terra` xhigh graded anonymized facts against the
ordered route names, including NEON for task 4. Physical sites were
scored separately. [Gateway protocol](../benchmarks/CODEX_AB.md).

| Question | Structural tokens | Owner-checked union tokens | Calls | Exact sites |
| --- | ---: | ---: | --- | --- |
| matchit insert to splice | 6,514 | 2,197 | 4 → 1 | 3/3 → 3/3 |
| base64 into_inner to write_final_leftovers | 4,472 | 3,342 | 4 → 2 | 2/2 → 2/2 |
| bytes put_u64 to as_mut_ptr | 7,041 | 2,213 | 6 → 1 | 3/3 → 3/3 |
| memchr build_forward_with_ranker to do_packed_search | 6,135 | 4,347 | 4 → 4 | 2/2 → 1/2 |
| Total | 24,162 | 12,099 | 18 → 8 | 10/10 → 9/10 |

Visible exchange (`o200k_base`) includes setup 5,873 each (server,
schemas, question and handles), gateway requests 822 → 364, evidence
17,194 → 5,613 and answers 273 → 249. Excludes hidden reasoning, shell
wrappers, client instructions and backend setup. MCP calls 18 → 6,
file reads 0 → 2, rejected requests 2 → 0. Sum of show-to-answer
intervals 86.25 → 47.62 s includes solver and process overhead.
Both passed 4/4 behavior checks and exposed all ten required source
lines, counting path source windows and reads.

In the last task the candidate solver used compact first. Its three
visible sites were 80, 91 and 115, with one more omitted. It inspected
115 and read two ranges, correctly identified NEON but cited the brace
at 133 instead of the call at 135. It never requested a path on this
task. The wrong path in mechanical replay and the agent's line counting
error are distinct. **No equal-quality win or release savings claim.**

## Shared evidence and operating cost

[Python binding check](evidence09.py) takes a snapshot identity, role,
use range, provider display and target ranges. Locations use half-open
UTF-8 offsets. Check file hashes, source bytes and a unique local handle.
All 3,205 frozen positions rebound to the expected indexed destinations.
This only verifies location mapping. The old decoded export retained
start positions and lacked a signed or embedded generation. The replay
reconstructs ASCII token ends and assumes the frozen inputs. A live
adapter must retain original ranges and capture dependency and build
identity at production time. Reject stale generations before reuse.

[Direct Roslyn](roslyn09.cs) used .NET SDK 11.0.100 and Roslyn 5.12
over local stdio. Two selected calls after a non-BMP character tested
UTF-16 conversion. The first yielded type IService, declaration
IService.Run(int) and a separate Service.Run(int) candidate. Only the
factory's return type changed. The previous generation was rejected,
the first static declaration became Service.Run(int), and the generic
factory's Service.Run(string) stayed selected. Five fresh processes
gave medians of 125.5 ms for the first request after launch, 0.59 ms
warm (11 repeats per process), 10.22 ms including edit, reindex and
rebinding, and 123 MiB peak child RSS. This two-file control lacks
MSBuild loading and concurrent edits.

Rust export wall medians across 20 crates were 2.02 s minimal and
6.16 s published, with median command peak RSS 577 and 864 MiB
(macOS time -l). These runs had different dependency caches and
overlapping activity. Offline sysroot metadata fell back to no-deps.
The figures cover individual commands and cannot size a resident
service. Keep export off the request path. Rust incremental recovery,
concurrent projects and cancellation remain open.

## Reproduction

Use an isolated data directory with Rust and C# grammars installed.
The private inputs in `.ai/cycle09` are local research artifacts.
The earlier `research/semantic-backends` checkout supplied the
`scip` and `hold` inputs. Preserve the originals. A clean checkout
alone supports the synthetic checks and Roslyn control.

- `crates/<package>-<version>` holds the published sources. Prepare
  dependencies separately in a private Cargo cache. Sixteen archives
  supplied locks. Cargo generated locks for atomic-waker, chunked_transfer,
  httpdate and version_check. Use disposable trusted builds.
- For each original sample, regenerate `<name>.sites` with
  [rust50](../engine/rust50.py) check, predictions and compare using the
  minimal manifest's default features. Preserve the indexed roots.
  `open.json` contains package, (relative path, one-based line, one-based
  UTF-8 column) and original scope for each filtered position.
- Run `rust-analyzer scip . --output <name>.scip` once per minimal and
  published root. Decode via the original `read.mjs` with
  `@scip-code/scip` 0.10.0. Keep UTF-8 use positions and all pairs of
  symbol and definition positions in `batch/<name>.targets` and
  `full/<name>.targets`. Copy the minimal targets to each sample.
  The original compare, filter and free scripts regenerate `open.json`.

```sh
d="$PWD/.ai/cycle09"
export SYNAPSE_DATA_DIR="$d/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0
export CARGO_HOME="$d/cargo" CARGO_TARGET_DIR="$d/target" CARGO_NET_OFFLINE=true
.venv/bin/python -m research.navigation.cargo09 "$d"
# With both Rust targets installed, add the two cross-target probes.
for target in x86_64-pc-windows-gnu wasm32-unknown-unknown; do
  flags=
  if test "$target" = wasm32-unknown-unknown; then flags="-C target-feature=+simd128"; fi
  CARGO_BUILD_TARGET="$target" RUSTFLAGS="$flags" .venv/bin/python - <<'PY'
import os
from pathlib import Path
from research.navigation.cargo09 import capture
base = Path(".ai/cycle09")
target = os.environ["CARGO_BUILD_TARGET"]
capture(next((base / "crates").glob("memchr-*")), base / "labels" / f"memchr.lib.{target}.json", False, True)
PY
done
.venv/bin/python -m research.navigation.rust09 "$d"
.venv/bin/python -c 'from pathlib import Path; from research.navigation.evidence09 import check_batch; check_batch(Path(".ai/cycle09").resolve())'
uv run --no-sync --with tiktoken==0.14.0 python -m research.navigation.paths09 "$d"
mkdir -p "$d/roslyn"
cp research/navigation/compilers/Audit.csproj "$d/roslyn/"
cp research/navigation/roslyn09.cs "$d/roslyn/Program.cs"
dotnet build "$d/roslyn" -c Release
.venv/bin/python -m research.navigation.evidence09 "$d/roslyn/bin/Release/net11.0/Audit.dll"
```

For a new paired run, use a fresh folder. The index preparation refuses
to overwrite a previous experiment. Run the pilot before solving.

```sh
export NATIVE09_INDEXES="$d/paired"
.venv/bin/python -c 'from pathlib import Path; from research.benchmarks.native09 import prepare_indexes; prepare_indexes(Path(".ai/cycle09").resolve())'
uv run --no-sync --with tiktoken==0.14.0 python -m pytest -q research/benchmarks/test_native09.py
.venv/bin/python -m research.benchmarks.native09 "$d/paired/run" prepare "$d/paired/roots.json"
```

Use sessions a and b with show, inspect or orient JSON, read and answer
as in the [cycle 8 protocol](../benchmarks/GUIDANCE08.md). Run blind
with tiktoken, score the anonymized facts, then join. Check hop
source windows separately from ordinary inspect and read projections.
