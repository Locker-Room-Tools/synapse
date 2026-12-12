# Go and Rust owners and same-file calls

Follow-up to the [polyglot audit](POLYGLOT.md) on the same local trees.
A scoped call now requires a bare call expression and a unique function
declaration in the same file and package or lexical module. A same-name
member does not qualify. Only this combination gets `invocation`.
Every other captured use bypasses enclosing-member resolution and stays
neutral. A unique-name reference can still be wrong.

| Frozen root | Owner test | Distinct qualified names before → after | Neutral scoped sites before → after | New scoped calls |
| --- | --- | ---: | ---: | ---: |
| Go 1.26.2 encoding/json, 95 files | 46 MarshalJSON implementations | 1 → 31 | 315 → 0 | 459 |
| Tokio 1.54.1 src, 380 files | 180 new methods | 10 → 153 | 170 → 0 | 132 |

Go names include the package and receiver base, e.g. `json.RawMessage.MarshalJSON`.
Pointer and type parameter syntax do not change the base. The Go query also
finds two MarshalJSON interface declarations, excluded from the 46.
Build variants can repeat a qualified name. Rust includes lexical modules,
impl types and any trait, e.g. `nested::<Box<T> as Build>::new`. It also
finds 58 additional trait methods including default bodies. File paths
remain part of symbol identity. We do not infer a crate's module tree from
paths. Physical containment still follows source spans.

Both reported false edges now return ambiguous neutral references.
At `encode.go:595` the use is builtin len. At `io/stdio_common.rs:152`
the use is Vec::new. Neither can supply a path.

## Compiler check

The active Go package had 105 bare calls to package functions. Of these
83 target the same file. All 82 emitted invocations in the eight active
files agreed with go/types on the target file and declaration line.
The remaining same-file call at `encode.go:400` occurs inside an anonymous
function. The enclosing function would be a misleading caller. The other
22 calls cross file boundaries. No builtin or conversion gained call
evidence in this comparison. The compiler result covers neither the other
87 Go files nor Rust.

Use the same Go installation as the source snapshot. Run from the
repository root with local tools and cached grammars.

```sh
export GOPROXY=off GOTOOLCHAIN=local
go list -f '{{.GoFiles}}' encoding/json
go run research/navigation/compilers/go_calls.go -sites > "$d/sites.tsv"
```

The TSV columns are caller basename, one-based line and UTF-8 byte column,
identifier, classification, target basename and target line. For each
indexed invocation in the active files, match `relations.from_file_path`,
`start_line`, `start_byte_col` and `to_name` against the first four columns.
Require `local-function` and compare the last two columns to the symbol
referenced by `to_symbol_id`. One active file, tables.go, had no bare calls.

## Navigation sample

Repeat the [polyglot procedure](POLYGLOT.md#reproduce) for Go and Rust with
cycle 11 as the baseline and this checkout in a fresh storage directory.
The new qualified names change symbol IDs. Sampling each build independently
by ID leaves zero shared Go samples and nine shared Rust samples.

For a paired comparison, keep the baseline's 64 selected declarations in
each language and find the unique row in the new symbols table matching
`(file_path, start_byte, kind, name)`. All 128 matched. Use the new ID and
handle in the same bare-name orient and independent inspection as
`research.navigation.polyglot.sample`.

| Paired sample | Found before → after | Total response tokens before → after |
| --- | ---: | ---: |
| Go | 58 → 58 | 94,526 → 80,540 |
| Rust | 55 → 55 | 97,652 → 98,882 |

The independently resampled sets found 54 Go and 46 Rust handles.
The paired totals include changed evidence and coverage, so they do not
measure equivalent payload compression.

## Limits and next step

The guard rejects files with parse errors. A potential shadow anywhere in
a callable can suppress a proof throughout that callable. Nested closures,
attributed Rust functions, receiver calls, qualified paths, macros and
unproven generic forms do not supply edges. Bare Rust turbofish calls are
eligible. Watch waits for a pending caller edit to enter the index before
using IDs from that parse.

For Go, measure how many of the 22 remaining cross-file calls can be
recovered with directory, package, test-file and build-constraint checks.
For Rust, verify a sample of scoped calls against compiler targets before
extending proof to associated functions or imported names.
