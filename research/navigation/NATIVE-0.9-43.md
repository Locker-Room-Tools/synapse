# 0.9 cycle 43 · Rust call sites in matchit

The original Cargo home could build matchit 0.8.4 offline but lacked
registry data needed to resolve the Rust standard library. With those
dependencies cached, the same analyzer supplied all six missing sites.
The existing adapter accepted every one. Keep its evidence rules and
the two MCP tools unchanged.

## Site reconciliation

The [replay](native43.py) regenerated the [cycle 13](NATIVE-0.9-13.md)
default library labels with rustc. The SHA-256 matched in all three
runs. Of 319 calls, 231 were external and 88 local. Six local calls
had no named caller, at 193:40, 193:53, 196:40 and 196:53 in params.rs
and 77:38 and 77:70 in tree.rs. These never entered the
[ordered manifest](coverage34.tsv). All 74 method and eight function
sites with named callers matched its declarations and source tokens.

All six omissions in the original run were in src/tree.rs. Positions
are one-based line and UTF-8 byte column. Target lines refer to the
function declaration, which can follow attributes in the index.

| Site | Caller | Target | Other sites proving the same pair |
| --- | --- | --- | --- |
| 57:35 | insert 54 | escape.rs 74 as_ref | 85:45, 102:22 |
| 163:52 | insert 54 | tree.rs 350 insert_route | 63:29, 193:32 |
| 206:35 | remove 203 | escape.rs 83 unescaped | 209:37, 227:45 |
| 234:55 | remove 203 | escape.rs 83 unescaped | 209:37, 227:45 |
| 246:55 | remove 203 | escape.rs 83 unescaped | 209:37, 227:45 |
| 260:72 | remove 203 | escape.rs 83 unescaped | 209:37, 227:45 |

At each site the structural reference, byte offset and caller agreed
with rustc. The original raw SCIP export had no use at that position.
The [producer](../../src/synapse/core/semantics/rust.py) requested
both enclosing functions, but the outgoing hierarchy contained no
matching call. Each selected site had an empty tuple, so no candidate
reached binding. Separate definition probes also returned empty lists
at all six and found the targets at 85:45 and 193:32.

With complete metadata each position had a SCIP use, an outgoing
call and a matching definition. The adapter returned a single call.
The replay checked unchanged inputs, the current snapshot, exact owner
and target handles and physical call sites. Binding rejected every
candidate under a different generation.

## Offline check

Run in a host-controlled directory using the server's toolchain and
Cargo home. This diagnostic uses the installed rust-src lockfile.
The bootstrap setting applies only to Cargo reading that toolchain
manifest. It is not a server setting.

```sh
lib="$(rustc --print sysroot)/lib/rustlib/src/rust/library"
host="$(rustc -vV | sed -n 's/^host: //p')"
RUSTC_BOOTSTRAP=1 cargo metadata --format-version 1 --frozen \
  --filter-platform "$host" --manifest-path "$lib/Cargo.toml" >/dev/null
```

The original cache failed on moto-rt, a dependency of std. The
archived cycle 13 analyzer log recorded the same error and a retry
with --no-deps. Explicitly pointing the analyzer at the installed
library sources alone left all six gaps. In a separate copy of the
prepared cache, withholding only the moto-rt registry index entry
reproduced the diagnostic and the entire original bound set. This
isolates metadata availability on this toolchain. It does not imply
that matchit itself uses moto-rt or that one package would suffice
to repair the original cache.

| Cargo home | std metadata | Bound library sites | Pairs | All bound sites |
| --- | --- | ---: | ---: | ---: |
| cycle09/cargo | failed | 76/82 | 46/46 | 149 |
| cycle43/minus | failed | 76/82 | 46/46 | 149 |
| cycle43/complete | passed | 82/82 | 46/46 | 96 |

All 88 shared sites retained their endpoints. Besides the six library
gains, examples/hyper.rs and tests/match.rs gained one site each.
The complete export lacked 61 previous uses in integration tests,
16 in insert.rs, 37 in match.rs and eight in remove.rs. These files
are outside the rustc --lib reference. Their correctness needs a
separate test-target comparison. Summing all bound calls would hide
the improvement in library coverage.

## Installed controls

The original [five-language replay](NATIVE-0.9-36.md#fixed-comparison)
matched all 159 recorded comparison rows from cycle 42. With the
prepared cache only the Rust batch and site summaries changed.
All 146 ordered cases and three depth limits stayed identical.
Verified direct pairs remained 131/136, structural pairs 75/136 and
bound labelled sites rose from 209/221 to 215/221. Neither arm
returned a path on the ten exclusions. A depth limit leaves longer
paths unresolved.

The [installed Rust controls](native27.py) verified source and manifest
edits, recovery after invalid locks and features, cancellation on edits
and EOF, a structural peer and restart. The full tests and navigation
suite passed 3,241 tests with 20 skips and one AnyIO pytest deprecation
warning. Ruff and strict mypy passed.

## Reproduction

Use the [cycle 42 wheel and offline tools](NATIVE-0.9-42.md#reproduction)
and [cycle 27 prerequisites](NATIVE-0.9-27.md) on macOS arm64 with Rust,
rust-src and rust-analyzer 1.92.0. Keep the host target, debug assertions,
default features, test cfg off and procedural macro expansion off.
The original cache is a frozen control. Use fresh directories for
the following one-time provisioning. Only the explicit fetch needs
network access. It reads the toolchain lockfile outside the project.

```sh
set -eu
umask 077
b="$PWD/.ai/cycle43"
d="$PWD/.ai/cycle09"
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true
lib="$(rustc --print sysroot)/lib/rustlib/src/rust/library"
mkdir -p "$b"
mkdir "$b/complete" "$b/minus"
mkdir "$b/complete/registry" "$b/minus/registry"
cp -R "$d/cargo/registry/index" "$d/cargo/registry/cache" "$b/complete/registry/"
(cd "$b" && CARGO_HOME="$b/complete" CARGO_NET_OFFLINE=false RUSTC_BOOTSTRAP=1 \
  cargo fetch --locked --manifest-path "$lib/Cargo.toml")
cp -R "$b/complete/registry/index" "$b/complete/registry/cache" "$b/minus/registry/"
mv "$b"/minus/registry/index/*/.cache/mo/to/moto-rt "$b/moto-rt"
```

With the three homes in place, run these offline checks from the root.

```sh
b="$PWD/.ai/cycle43"
d="$PWD/.ai/cycle09"
py="$PWD/.ai/cycle42/venv/bin/python"
export RUSTUP_TOOLCHAIN=stable CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$(rustc --print sysroot)/lib"
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1 SYNAPSE_DATA_DIR="$b/data"
.venv/bin/python -m research.navigation.native43 "$PWD/.ai"
for home in "$d/cargo" "$b/complete"
do
  export CARGO_HOME="$home" CARGO_TARGET_DIR="$b/target-${home##*/}"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native34 \
    "$PWD/.ai" "$py" "$PWD/.ai/cycle36/csharp/out/bin/RoslynProject/release"
done
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native27 \
  "$py" "$d/bin/rust-analyzer" "$d/batch" "$d/crates/matchit-0.8.4"
```

This experiment assumes stable caches during each server session.
Updating Synapse alone does not populate them. [Cycle 44](../NEXT.md#09-cycle-44--rust-toolchain-coverage)
will check a second crate and incomplete toolchains before changing
host provisioning.
