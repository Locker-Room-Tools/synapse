# 0.9 cycle 44 · Rust toolchain coverage

**Decision.** Check for matching rust-src and offline standard library
metadata when provisioning the trusted host. A failed check signals
possible coverage loss. It cannot say which project calls will be
missing. Keep individually verified calls available. Leave the
adapter, structural fallback and two MCP tools unchanged.

## Comparison

The [replay](native44.py) used memchr 2.8.3 and matchit 0.8.4 on
aarch64-apple-darwin with Rust and rust-analyzer 1.92.0. It kept the
host target, default features, debug assertions, no test cfg and no
procedural macro expansion. Each run regenerated the [cycle 13](NATIVE-0.9-13.md)
rustc library labels byte for byte. A hit requires the same file,
one-based UTF-8 byte column and line, a bound call site and both
indexed declarations matching the compiler.

| Host state | memchr sites | memchr pairs | matchit sites | matchit pairs |
| --- | ---: | ---: | ---: | ---: |
| No rust-src, complete registry | 353/671 | 295/440 | 76/82 | 46/46 |
| Sources, original registry | 357/671 | 299/440 | 76/82 | 46/46 |
| Sources, only moto-rt index entry withheld | 357/671 | 299/440 | 76/82 | 46/46 |
| Sources and repaired registry | 357/671 | 299/440 | 82/82 | 46/46 |

Pairs deduplicate the exact labelled sites by caller and target. The
original and one-entry controls agreed on every hit. No previously
matched library site disappeared or changed endpoints after repair.

All four states verified the 32 memchr and 56 matchit historical
routes, with 77 and 128 hops respectively. These are the ordered
known-handle questions on the private graph copies from cycle 13.
The two selected memchr files retained 96/99 sites throughout.
The four additional sites were outside that sample, in
`src/arch/all/twoway.rs`. Both find_small_imp and find_large_imp call
is_effective and find after pre.as_mut(), at 190:24, 191:32, 240:24
and 241:32. All four had empty evidence without sources. The
[six matchit sites](NATIVE-0.9-43.md#site-reconciliation) also needed
complete metadata. Other calls already proved those three pairs.

## Installed recovery

The replay copied the host compiler, Cargo, driver and compiled target
libraries into a temporary sysroot. The tool path excluded rustup.
The host installation stayed untouched. Each probe ran before the
corresponding analysis in a host-controlled directory. It checked the
source manifest, then ran [frozen Cargo metadata](NATIVE-0.9-43.md#offline-check).
Both incomplete registries reported moto-rt. The replay treats other
failures as unexpected, since it is testing a specific fixture.

The [cycle 42 wheel](NATIVE-0.9-42.md#reproduction) served fresh stdio
sessions against the same indexed projects. Each session exposed
only orient and inspect. With the same handles and source bytes:

- Both memchr paths to is_effective returned no path without rust-src.
  After linking the installed sources into the isolated sysroot, both
  returned one verified hop at 190:24 and 240:24.
- With the one-entry omission, matchit insert reached as_ref at
  85:45. Restoring that entry in a private copy of the Cargo home
  moved the selected hop to 57:35 on restart.

Keep the diagnostic in host setup. A normal project build can
succeed in all these states. The replay ran offline. It introduced
no new checks or downloads in navigation. This trial
assumes stable host inputs during each session. It does not test live
cache replacement or other targets.

## Remaining sites

The memchr library capture contains 1,176 labels. Exclude 444 external
targets and 61 local calls without a named caller. The matchit capture
excludes 231 external targets and six unnamed local calls from 319.
Neither capture contains ambiguous labels.

For the 314 unmatched memchr sites on the repaired host, compare the
batch at the compiler byte position and walk syntax ancestors at the
target declaration and the use with [source_tree](rust09.py).

| Observed evidence | Sites | Compiler target |
| --- | ---: | --- |
| Reference | 223 | Trait method, 215 in vector.rs and eight in packedpair/mod.rs |
| Candidate | 53 | Trait method in ext.rs |
| Macro argument without a selected site | 37 | 35 trait methods and two other methods |
| Different column | 1 | Inherent method |

The last case is `src/arch/aarch64/neon/packedpair.rs` line 73.
rustc marks Finder at column 34 in `Finder::<uint8x16_t>::new`.
The bound use marks new at 56. Both endpoints agree. Keep the
exact-column rule. In the original two-file sample the three gaps
are index1 and index2 in debug_assert_ne! and the rank trait method.

Inactive references and unlabelled calls stay separate. A library
build cannot validate changes to tests, examples or benchmarks.

| Host state | memchr inactive | matchit inactive | matchit tests | Examples | Benchmarks |
| --- | ---: | ---: | ---: | ---: | ---: |
| No rust-src | 39 | 0 | 68 | 1 | 2 |
| Original registry | 126 | 2 | 68 | 3 | 2 |
| Withheld index entry | 126 | 2 | 68 | 3 | 2 |
| Repaired registry | 126 | 12 | 8 | 4 | 2 |

[Cycle 45](../NEXT.md#09-cycle-45--rust-trait-evidence) will distinguish
evidence for a trait declaration from evidence for an implementation.
No trait or macro case gained admission in this cycle.

## Reproduction

Use the [cycle 43 offline setup](NATIVE-0.9-43.md#reproduction),
including the frozen Cargo homes, matching rust-src, the cycle 9
crate copies and routes.jsonl, and both cycle 13 default.labels files.
The isolated toolchain copy is specific to this macOS arm64 build.
Run from the worktree root with the pinned tools already installed.

```sh
umask 077
b="$PWD/.ai/cycle44"
mkdir -p "$b"
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_DATA_DIR="$b/data"
export SYNAPSE_SHARED_WATCH=0 SYNAPSE_WATCH_EVENTS=0
uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native44 "$PWD/.ai"
export SYNAPSE_SHARED_WATCH=1 SYNAPSE_WATCH_EVENTS=1
export CARGO_HOME="$PWD/.ai/cycle43/complete" CARGO_TARGET_DIR="$b/full-target"
uv run --offline --no-sync --with tiktoken==0.14.0 python -u -m research.navigation.native34 \
  "$PWD/.ai" "$PWD/.ai/cycle42/venv/bin/python" "$PWD/.ai/cycle36/csharp/out/bin/RoslynProject/release"
```

The five-language replay matched all 146 ordered cases, three limits
and ten batch and site summaries of the prepared cycle 43 run.
Verified pairs stayed at 131/136, structural pairs at 75/136 and
labelled sites at 215/221. Ruff and strict mypy passed. The full tests
and navigation suite passed 3,241 tests with 20 skips and one AnyIO
pytest deprecation warning.
