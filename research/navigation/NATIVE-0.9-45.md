# 0.9 cycle 45 · Rust trait evidence

**Decision.** A verified direct use can identify a trait declaration
without identifying the body that executes. Retain the declaration for
internal point inspection. Count it under `coverage.excluded_sites.declaration`
on verified paths. An implementation selected by both exports remains
a candidate. Neither role enters incoming or outgoing path traversal.

## Frozen memchr comparison

The [replay](native45.py) uses the [cycle 44 prepared host](NATIVE-0.9-44.md)
and memchr 2.8.3. It checks the full rustc label digest and the ordered
digest of 276 file, line, byte-column and original role tuples. The
original sample contained 223 references and 53 candidates. The 37
macro arguments and one different-column use stay outside this sample.
The compiler capture runs after analysis and supplies no producer input.

| Sites | SCIP and outgoing hierarchy | Compiler and index | Result |
| ---: | --- | --- | --- |
| 200 | Same trait signature | Exact declaration handle | Declaration |
| 6 | Same trait method with a default body | Exact declaration handle | Declaration |
| 53 | Same implementation | rustc names the trait method, the implementation has a different handle | Candidate |
| 16 | SCIP points into a let binding, hierarchy names the trait method | No matching indexed SCIP destination | Unavailable reference |
| 1 | SCIP names an implementation, hierarchy names the trait method | The indexed SCIP handle differs from the compiler declaration | Unverified reference |

The 53 implementation targets were distance (37) and as_usize (16)
in ext.rs. The 16 missing destinations split evenly between first_offset
and last_offset. The other disagreement was load_unaligned in vector.rs
at 313:19. Keep the two backend signals independent. Agreement on an
implementation in this sample did not establish the compiler's static
trait target.

The [Rust adapter](../../src/synapse/core/semantics/rust_calls.py)
checks the snapshot, direct call syntax, caller, activity and exact
target agreement before assigning the declaration role. The destination
must name a method in a trait. A foreign function signature stays a
reference. Shared binding checks the declaration span and live source.
The same 358 sites reached the call batch, including the separately
tracked column discrepancy. The exact library score remains 357/671.
The new role accounts for 206 of the previous 969 references.

## Receiver edit

The fixture declares a required method and a provided method. Red
implements the first and inherits the second. Tan implements both.
One source edit changes only the receiver initializer from Red to Tan.
Both builds ran offline. Generic and dynamic callers each returned
13 for Red and 24 for Tan. In both callers the two exports pointed
to the same trait methods for both builds.

| Observation | Red | Tan |
| --- | ---: | ---: |
| Result from selected | 13 | 24 |
| Required method candidate line | 8 | 11 |
| Provided method destination | Declaration at 3 | Candidate at 12 |
| Declaration / candidate counts | 5 / 1 | 4 / 2 |

Internal inspection opened each bound target with its role intact.
The new wheel served both generations in one stdio session with the
same handles and exactly two tools. The ordinary run → selected hop
survived the edit. For each generation the three callers had no
verified path to any of the five declaration and implementation
handles. All 30 searches completed without a traversal limit. These
exclusions protect the evidence contract. They do not prove that the
program never executes those methods.

The [cycle 12 controls](NATIVE-0.9-12.md#fixed-controls) retained
eleven active sites and six explicit inactive results across seven
configurations. The [five-language replay](NATIVE-0.9-36.md#fixed-comparison)
matched all 146 ordered cases, three limits and ten batch and site
summaries before and after the change. Verified pairs remained
131/136, structural pairs 75/136 and bound labelled sites 215/221.
Ruff and strict mypy passed. The full tests and navigation suite
passed 3,243 tests with 20 skips and one AnyIO pytest deprecation
warning.

## Reproduction

Use the [cycle 44 prerequisites](NATIVE-0.9-44.md#reproduction),
including the cycle 43 complete Cargo home, both installed Rust
targets, the cycle 12 published roots and the cycle 36 Roslyn helper.
The development wheel still declares version 0.8.0. Use the local
build in the commands below. The package on the release tag lacks
these changes.

```sh
umask 077
b="$PWD/.ai/cycle45"
d="$PWD/.ai/cycle09"
mkdir -p "$b"
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/target"
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_DATA_DIR="$b/data"
uv build --offline --wheel --out-dir "$b/dist"
uv venv --offline --python .venv/bin/python "$b/venv"
py="$b/venv/bin/python"
uv pip install --offline --python "$py" "$b"/dist/*.whl watchfiles
export SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0
uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native45 "$PWD/.ai"
n="$b/controls"
mkdir "$n"
cp -R .ai/cycle12/crates "$n/"
cp research/navigation/scip10.mjs "$n/"
cp -RL "$d/batch/node_modules" "$n/"
SYNAPSE_DATA_DIR="$n/data" CARGO_TARGET_DIR="$n/target" \
  .venv/bin/python -m research.navigation.native12 "$n" "$d/bin/rust-analyzer" \
  matchit.default bytes.default memchr.default memchr.windows \
  foldhash.default foldhash.minimal httparse.default
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
  "$PWD/.ai" "$py" "$PWD/.ai/cycle36/csharp/out/bin/RoslynProject/release"
```

[Cycle 46](../NEXT.md#09-cycle-46--c-conditional-signatures) returns
to the 13 rejected Serilog sites under conditional method signatures.
