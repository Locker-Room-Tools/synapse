# 0.9 cycle 13 · Rust path replay

**Decision.** Move generation-scoped call traversal into the internal
navigation layer next. Keep the public tools on the structural index.
On 88 known positive pairs the provider replay returned 88 verified
paths, including the three [cycle 9 failures](NATIVE-0.9-09.md#path-replay).
The structural index returned two. The questions cover two crates and
short paths. They cannot establish general coverage or precision.

## Fixed sample and scoring

The [replay](paths13.py) reads only the endpoint pairs of the cycle 9
`functions` arm. It preserves their order within each crate and checks
the digest of each ordered list. Use all 32 memchr 2.8.3 pairs from
`src/memmem/mod.rs` to `src/memmem/searcher.rs`, followed by all 56
matchit 0.8.4 pairs. Endpoints map to the innermost indexed functions
containing the frozen offsets. This measures path search with known
handles. It omits agent retrieval, orientation, fallback and token cost.

- Collect indexed references and their enclosing function names from
  both memchr files and the matchit source directory. Use one configured
  SCIP export per generation and query the [call hierarchy](hierarchy12.py)
  for each selected file. No compiler labels enter selection or traversal.
- Require the [cycle 12 checks](NATIVE-0.9-12.md#evidence-contract),
  matching use coordinates and an indexed owner equal to the relation
  source. Reject an entire batch on mixed generations or misplaced facts.
- Run the same `inspect_symbols(mode="path")` search on two private
  SQLite copies. One preserves all structural relations. The other
  disables **all** structural invocations before projecting verified
  calls onto the corresponding indexed rows. It cannot fall back through
  an inactive, conflicting or unknown site. The replay uses the existing
  scoped resolution encoding only inside this copy. No database or
  trust changes ship. A future adapter must preserve provider provenance.
- Keep the ordinary five-hop, 64-node, 128-row and 1,024-outgoing-scan
  limits and non-exhaustive coverage. A miss remains inconclusive.
  After both searches, run [Cargo label capture](cargo09.py) for the
  same target, sources and default features. Check each hop against
  rustc HIR and THIR at the exact file, line and byte column. Check
  both declarations with the [existing prefix rule](rust09.py).
  The public path omits columns, so every eligible column for that
  hop must agree. A missing or ambiguous label fails verification.

## Results

Host is aarch64-apple-darwin with rustc and rust-analyzer 1.92.0.
The Windows row cross-compiles the edited source for x86_64-pc-windows-gnu.

| Case | Pairs | Structural verified | Provider verified | Provider misses | Provider hops | Unsupported paths in either arm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| memchr host | 32 | 1 | 32 | 0 | 77 | 0 |
| memchr after edit | 32 | 1 | 28 | 4 | 67 | 0 |
| memchr Windows after edit | 32 | 1 | 28 | 4 | 67 | 0 |
| matchit host | 56 | 1 | 56 | 0 | 128 | 0 |

The original host cases contain 59 two-hop and 29 three-hop routes.
Their 205 hop occurrences reuse 63 distinct witnessed edges. In the
historical cycle 9 owner-filtered replay the same pairs gave 76 verified
routes, nine misses and three unsupported routes. That run used minimal
manifests and a different retrieval workflow. The comparison here uses
the published manifests and known handles throughout.

### What changed after the edit

Four routes to `do_packed_search` used line 135 on ARM, including the
three previously reported at line 80. In a disposable copy we replaced
only the call at 135 with a same-width boolean expression to preserve
endpoint offsets. All four routes disappeared. Switching the edited
copy to Windows recovered those four through line 80. Four different
routes to the ARM-specific `neon` function at line 142 then disappeared.
The equal miss counts mask a complete change in the affected endpoints.

Both transitions rejected a deliberately mixed batch. The ordered
endpoint handles stayed stable. For all four cases, a clean structural
rebuild with the same provider batch reproduced selection, accepted
edges and both route lists. Re-reading the original structural graph
after each projection also reproduced the baseline.
Two full runs yielded byte-identical route files for both arms in all
four cases. A separate [watcher check](native11.py) with `--calls`
observed source after 62–91 ms and verified evidence after 4.84–6.23 s
across three saves. This timing covers the small cycle 12 fixture only.

### Coverage

The counts below refer to **indexed references**, including non-calls.
They cannot be used as a call recall denominator.

| Case | Verified calls | Inactive | Unverified reference | No binding | No SCIP use |
| --- | ---: | ---: | ---: | ---: | ---: |
| memchr host | 96 | 26 | 31 | 80 | 70 |
| memchr edited | 95 | 26 | 31 | 81 | 70 |
| memchr Windows | 110 | 17 | 35 | 86 | 55 |
| matchit host | 76 | 2 | 12 | 33 | 317 |

Only returned paths were scored against the compiler. There were no
trait candidates or ambiguous facts in this selection. The separate
[negative control](test_paths13.py) starts with a working structural
two-hop chain and withholds its second hop for absent, duplicate,
inactive, candidate, unverified, conflicting and targetless evidence.
The [adapter tests](../../tests/core/semantics/test_rust_scip.py)
exercise the distinction between trait implementations and declarations.

## Reproduction

Use the [cycle 12 prerequisites](NATIVE-0.9-12.md#reproduction-and-limits), the
[cycle 9 ordered routes](NATIVE-0.9-09.md#reproduction) and trusted
published roots under `$b/crates`. Provide the existing decoder modules
next to `scip10.mjs`, an offline Cargo home and both target libraries.
These explicit research runs can execute local build scripts.

```sh
b="$PWD/.ai/cycle13"
cp research/navigation/scip10.mjs "$b/"
export CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$b/target"
export SYNAPSE_DATA_DIR="$b/data" SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0
.venv/bin/python -m pytest -q research/navigation/test_paths13.py tests/core/semantics
.venv/bin/python -m research.navigation.paths13 "$b" "$(command -v rust-analyzer)" \
  "$PWD/.ai/cycle09/routes.jsonl"
```

Local analyzer logs include incomplete SCIP definitions and an offline
sysroot metadata fallback to `--no-deps` for missing `moto-rt`. External
inputs are frozen and procedural macros disabled. The synchronous
replay checks generations and reindexes between cases. Live publication
during traversal, broad build discovery and longer paths remain open.
