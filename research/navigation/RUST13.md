# Rust call and signature checks, cycle 13

Baseline `8fcfa06`. The two library roots are Cargo registry sources for
Tokio 1.54.1 and serde_json 1.0.154 on aarch64-apple-darwin. The Tokio
source is the same version as the [owner audit](OWNERS12.md). The
[compiler join](compilers/rust_calls.py) uses rustc 1.92.0 HIR. It checks
call sites at UTF-8 byte columns and compares both caller and callee
declarations by file and byte position using compiler owner IDs. Indexed
ranges include leading docs. The join skips line comments and the three
accepted inline hints when aligning them with compiler signatures.

| Library and build | Indexed before → after | Both endpoints match before → after | Unjoined after | Disagreements after |
| --- | ---: | ---: | ---: | ---: |
| Tokio, features below | 132 → 144 | 103 → 113 | 31 | 0 |
| serde_json, default | 65 → 109 | 50 → 53 | 56 | 0 |
| serde_json, float_roundtrip | 65 → 109 | 65 → 109 | 0 | 0 |

The two serde_json rows cover the same index. Enabling float_roundtrip
compiles the lexical module. Do not add these rows. Tokio includes Windows
and optional code outside the compiler configuration. Unjoined calls may
also reflect unsupported HIR shapes. None count as verified. This is a
check of indexed direct calls, without a recall estimate. It does not
verify method dispatch or all build configurations.

The query now allows `#[inline]`, `#[inline(always)]` and `#[inline(never)]`
on either endpoint. Other attributes still block proof, including mixed
attribute lists in either order. The indexes retained all 197 original
calls and added 56. Of those additions, 54 matched both compiler endpoints.

## Navigation and engine cost

The first line of an attributed declaration was often a doc comment or
attribute. The signature now starts at the declaration header. The
10,402 IDs, handles and source spans were unchanged. The number of
function and method signatures beginning with a comment or attribute
fell from 2,112 to zero in Tokio and from 535 to zero in serde_json.

Only decode through the first newline when extracting a signature. On
the exact declaration ranges presented to the helper, 36 alternating
in-process runs gave these median times. Output matched for every range.

| Library | Decoded bytes before → after | Signature extraction before → after |
| --- | ---: | ---: |
| Tokio | 1,789,852 → 322,625 | 4.08 → 1.98 ms |
| serde_json | 420,332 → 78,060 | 0.89 → 0.45 ms |

This measures one helper. The [16-project replay](../benchmarks/PRIMARY.md)
also gave identical graph digests and observations across the decoding
optimization. For the other changes, the 64 Rust pairs went from 77,889
to 78,077 tokens with corrected signatures and 78,120 with inline calls.
Orientation held at 62 hits. Visible sites rose from 295 to 296. No
paired source text shortened. All 192 non-Rust observations matched.

To diagnose the previous 2.2% increase, compare the 61 shared Rust probes
from `900d9f7` and cycle 12. Orient grew by 573 tokens and inspect by
1,046. Tokenizing the inspect coverage values separately gave 4,532 →
5,601, the largest increase. Qualified names rose from 292 to 535.
Sibling arrays stayed near 19,270. Field counts exclude keys and JSON
boundaries and do not add up exactly. In the 64 current probes, 345 of
605 siblings are imports. Keep the coverage warnings. Evaluate any
sibling policy separately on tasks that require imports.

## Reproduction

Use an isolated Cargo driver with an empty src/lib.rs and these dependencies.
Use a populated Cargo cache, the repository dev environment and the Rust
grammar. Run cargo check before collecting HIR. The unstable dump format
is specific to this research probe. The engine does not invoke rustc.

```toml
[package]
name = "synapse-probe"
version = "0.0.0"
edition = "2021"
[dependencies]
tokio = { version = "=1.54.1", features = ["rt-multi-thread", "sync", "time", "io-util", "fs", "macros", "io-std", "net", "signal", "process"] }
serde_json = "=1.0.154"
```

From the driver directory, keep the same lockfile for both runs.
Repeat the serde_json build with `features = ["float_roundtrip"]` in
its dependency table. Save the two dumps separately.

```sh
cargo check --offline
for pkg in tokio serde_json; do
  RUSTC_BOOTSTRAP=1 cargo rustc --offline --locked -p "$pkg" --lib -- \
    -Zunpretty=hir-tree > "$pkg.hir"
done
```

Copy each corresponding registry package's src directory to a fresh root
named after the package and version. Keep absolute paths in the dump.
From the Synapse checkout run the following for each root, compiler dump
and runtime under test. Set root and dump to their absolute paths.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
export SYNAPSE_DATA_DIR="$(mktemp -d)"
python -m synapse index "$root" --force
python -m research.navigation.compilers.rust_calls "$root" "$dump"
```
