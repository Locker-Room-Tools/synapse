# Cycle 43 · Rust hints across builds

Keep conditional Rust hints heuristic. Both compiler checks flagged the
three [remaining Tokio mismatches](RUST42.md) without losing a correct
hint in the library samples. The controls show why neither check
establishes a call. No runtime, index or wire change.

## Paired builds

Run the [offline audit](compilers/rust_builds.py) twice per unchanged
index at `5c769bd`. Use the [cycle 39 cross-file sample](GRAPH39.md#go-and-rust)
and the [same hint comparison](compilers/rust_guards.py) as cycle 42.
The label comes from a local free-function call in rustc HIR. A hit
requires an indexed function in the target file with a range containing
the compiler signature line. Other sites lack a single unique-name hint.

| Build | Sites | Other | Hits | Wrong | Wrong with file absent | Imports agree / conflict / unknown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tokio 1.54.1 cycle 13 | 312 | 232 | 77 | 3 | 3 | 50 / 3 / 27 |
| Tokio 1.54.1 rt, fs | 123 | 77 | 43 | 3 | 3 | 34 / 3 / 9 |
| serde_json 1.0.154 float_roundtrip | 36 | 7 | 29 | 0 | 0 | 9 / 0 / 20 |
| serde_json 1.0.154 default | 9 | 2 | 7 | 0 | 0 | 5 / 0 / 2 |

Builds overlap. Do not sum their sites. The file check looks up the
hint's file in rustc dep-info. All hits were listed. The import check
uses HIR `Use` owners, independent of call expression resolutions. It
compares the hint with the function behind a single explicit local
binding or one imported module prefix. Rustc resolves re-exports.
Unmatched or competing bindings stay unknown. All conflicts in the table
were wrong hints, and all unknowns were hits.

In both Tokio builds, `fs/mocks.rs` was absent. The direct import in
`fs/file.rs` at calls 830 and 910 and the `sys` module re-export used at
`io/blocking.rs:86` resolved to `runtime/blocking/pool.rs:257`. The
hint still targeted `fs/mocks.rs:147`. These checks would suppress
a hint. They would neither index the macro-wrapped function nor prove
a replacement edge.

## Controls

The [nine-file fixture](compilers/test_rust_builds.py) compiles one
source snapshot four ways. It checks all eight call destinations before
comparing the two filters. Each filter runs independently.

| Enabled flags | Hits | Wrong | Wrong removed by missing file | Wrong removed by import conflict | Hits lost to import conflict |
| --- | ---: | ---: | ---: | ---: | ---: |
| Neither | 3 | 5 | 2 | 4 | 1 |
| test | 5 | 3 | 0 | 2 | 1 |
| feature="alias" | 4 | 4 | 2 | 3 | 1 |
| Both | 6 | 2 | 0 | 1 | 1 |

- Two calls through `api` and `front` switch from a wrapped function
  to a mock under `--cfg test`. Both filters preserve the test hits.
- An unconditional `#[path]` alias keeps `shared.rs` active despite a
  test-only module declaration. The feature changes which `switch`
  is re-exported while both implementations' files stay listed. The
  import check detects that change. File membership misses it.
- A block-local glob in `shadow.rs` supersedes the file-level import.
  Rejecting a conflicting hint loses a correct target. Reversing the
  imports in `reverse.rs` makes the file-level binding agree with a
  wrong hint. The probe flattens lexical scopes and ignores globs.

The probe rejects a missing library root and cross-file labels outside
the supplied dependencies. The fixture detects test HIR paired with
library dep-info, but mixing the two feature builds escapes that check.
The caller must supply matching sources, index, HIR and dep-info.
Even exact file and line matches cannot distinguish two module
instances of the same source. Next test lexical scope and module identity
against a clean full test build before considering any build-specific
filter. The [partial Tokio test build](RUST41.md#build-controls) remains
excluded.

## Reproduce

Darwin arm64, rustc 1.92.0, Python 3.14.4. Use the
[cycle 13 driver and indexing steps](RUST13.md#reproduction) with
`float_roundtrip` enabled for the first driver. In a separate clean
driver, replace Tokio features with `["rt", "fs"]` and use default
serde_json. For each driver save the matching `.d` file for each crate
from `target/debug/deps` immediately after `cargo check --offline`,
before dumping HIR. Use absolute registry source paths and keep each
crate's indexed copy named after its package and version.

```sh
python -m research.navigation.compilers.rust_builds "$tokio_root" "$tokio_dump" "$tokio_deps"
python -m research.navigation.compilers.rust_builds "$serde_root" "$serde_dump" "$serde_deps"
python -m pytest -q research/navigation/compilers/test_rust_builds.py
```
