# Cycle 50 · Rust calls against rustc

**All 66 trusted calls selected the compiler's caller and target.** Only
16 matched both raw declaration spans. At the other 50 sites, the index
includes leading comments or attributes that rustc omits. All ends match.
After checking those prefixes, coverage is **66/2,502 (2.64%)**, including
**0/1,088 across files**. No external or indirect control was trusted.
RC2 and `d592559` agree on every trusted row.

| Library | Active files | Eligible | Cross-file | Trusted | Raw span hits | Controls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| base64 0.22.1 | 16 | 91 | 37 | 12 | 0 | 186 |
| bytes 1.12.2 | 18 | 477 | 139 | 0 | 0 | 582 |
| hashbrown 0.17.2 | 16 | 672 | 241 | 4 | 0 | 617 |
| httparse 1.10.1 | 5 | 106 | 54 | 11 | 0 | 70 |
| httpdate 1.0.3 | 2 | 20 | 0 | 16 | 16 | 49 |
| itoa 1.0.19 | 2 | 12 | 1 | 0 | 0 | 55 |
| matchit 0.8.4 | 6 | 82 | 62 | 2 | 0 | 226 |
| memchr 2.8.3 | 24 | 671 | 479 | 15 | 0 | 442 |
| once_cell 1.21.4 | 3 | 109 | 11 | 1 | 0 | 131 |
| ryu 1.0.23 | 12 | 74 | 59 | 0 | 0 | 147 |
| slab 0.4.12 | 2 | 18 | 5 | 0 | 0 | 116 |
| smallvec 1.16.6 | 1 | 170 | 0 | 5 | 0 | 238 |
| Total | 107 | 2,502 | 1,088 | 66 | 16 | 2,859 |

## Independent evidence

The [checker](rust50.py) first compiles metadata with ordinary rustc and
takes active files from compiler dep-info. Two diagnostic passes use
identical flags. Read function, trait item and implementation item spans
from HIR. Read typed call expressions from THIR and join the body owner
and selected `FnDef` to HIR by crate-local definition ID and full path.
This includes static trait declarations and generic calls. It cannot
identify a runtime dispatch target. The build uses direct rustc flags,
without Cargo build scripts, test targets, dependency resolution or
additional feature combinations.

Of 8,447 THIR calls, exclude 490 without the HIR call flag, 2,332 without
a root-context span in an active source file, and 25 without a simple
identifier or path at the span start. This last filter accepts ordinary
paths and turbofish on the final name. It misses more complex forms such
as qualified types. Macro inputs may retain source spans even when the
expansion has a synthetic span. This measures typed calls, so discarded
macro tokens and constructors lowered to data expressions fall outside
the denominator.

Of 5,600 keyed sites, 239 lacked a source function or method owner,
including 146 with a source target. None were trusted. Among the rest,
2,502 had a source function or method target, 2,857 selected an external
definition and two were indirect. Keep local IDs without a source
declaration separate if encountered. There were none in these builds.

Reindex the complete extracted crates including inactive files. Restrict
predictions only by active caller file. Join on relative path and physical
one-based line and UTF-8 byte column of the leaf identifier. Reject duplicate
keys on either side. Require `exact` or `scoped` invocation evidence. All
66 joined trusted rows were scoped. Check each endpoint's path, kind,
name and zero-based UTF-8 byte span. Raw precision was 16/66 (24.2%)
and raw coverage 16/2,502 (0.64%). There were 37 differences at both
starts, eight at just the caller and five at just the target. For the
second score require identical end offsets and accept an earlier start
only if the entire gap consists of line comments or single-line outer
attributes with trailing whitespace. Precision under this rule was 66/66.
The small sample covers only same-file free function targets.

Two trusted rows were unmatched in reverse, both inside the inactive
`#[cfg(test)]` module at memchr `src/arch/all/twoway.rs:671`, calls on
lines 696 and 706. Keep them outside both precision scores.

## Where the graph stops

| Static target | Trusted after prefix check | Matching hints | Wrong caller hints | Ambiguous | Unresolved | Missing |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Same-file function | 66 | 152 | 0 | 21 | 11 | 0 |
| Cross-file function | 0 | 163 | 2 | 23 | 0 | 0 |
| Same-file method | 0 | 428 | 1 | 692 | 0 | 43 |
| Cross-file method | 0 | 175 | 1 | 662 | 16 | 46 |

At httpdate `src/date.rs:150:12`, the call to `is_leap_year` reaches
line 418 with exact spans. At bytes `src/buf/buf_impl.rs:2375:13`,
rustc selects `BufMut::put` at `src/buf/buf_mut.rs:202`. The reference
is ambiguous. The 89 missing rows are all method sites.

Promoting unique-name function and method hints would add 918 matching
edges, four wrong callers and **303 wrong external bindings**. Eight
more external controls pointed to modules. At httpdate
`src/date.rs:227:11`, the formatter's `write_str` points to a method in
`benches/benchmarks.rs:33`. At base64 `src/engine/mod.rs:120:32`, the
hint reaches `encoded_len` but the index assigns the call to `encode`
instead of its nested function `inner`. The other three caller differences
are also nested functions at base64 line 207 and bytes
`src/bytes_mut.rs:1336,1338`. Keep hints neutral. Next test explicit
module paths with competing imports, conditional modules and nested
callers before considering wider trust.

## Comparison with v0.8.0rc2

Of 5,602 JSONL records including extras, 49 changed. Integration replaced
33 unique-name field targets with unresolved references (eight same-file
calls, 17 external controls and eight excluded owners). For example,
base64 `src/engine/mod.rs:267:9` calls a nested function named `inner`.
RC2 pointed at a field in `src/read/decoder.rs`. Integration also added
16 neutral macro-argument rows, including 15 matching same-file function
hints and one ambiguous external control. The first group includes
`complete!(skip_empty_lines(&mut bytes))` at httparse `src/lib.rs:489:19`.
Trusted precision and coverage were unchanged.

## Reproduce

2026-12-13, macOS arm64, rustc 1.92.0 (`ded5c06cf`), Python 3.14.4,
tree-sitter 0.27.0, language pack 1.28.1 with the Rust grammar present.
The diagnostic format is unstable and specific to this compiler.
Only the two dump subprocesses set `RUSTC_BOOTSTRAP=1`. No compiler or
dependency changes ship in the runtime. Two integration runs agreed on
all site categories. A separate RC2 run used the same compiler inputs.

Use trusted cached Cargo archives with the versions above. Select the
installed 1.92.0 toolchain. With Synapse's locked dev and events extras
active, run the following from the checkout. The feature lists are
literal rustc configuration flags. Add `--sites` for JSONL comparisons.
The exploratory ascii 1.1.0 build failed with E0170 and contributes no
sites.

```sh
export SYNAPSE_DATA_DIR="$(mktemp -d)"
work="$(mktemp -d)"
cache="$HOME/.cargo/registry/cache/index.crates.io-1949cf8c6b5b557f"
for crate in base64-0.22.1 bytes-1.12.2 hashbrown-0.17.2 httparse-1.10.1 \
    httpdate-1.0.3 itoa-1.0.19 matchit-0.8.4 memchr-2.8.3 once_cell-1.21.4 \
    ryu-1.0.23 slab-0.4.12 smallvec-1.16.6
do
    tar -xzf "$cache/$crate.crate" -C "$work"
    case "$crate" in
        base64-*|memchr-*) set -- std alloc ;;
        bytes-*|httparse-*|slab-*) set -- std ;;
        once_cell-*) set -- std alloc race ;;
        *) set -- ;;
    esac
    python -m research.engine.rust50 "$work/$crate" --features "$@"
done
python -m pytest -q research/engine/test_rust50.py
```

For RC2, export `v0.8.0rc2`'s `src/synapse` with `git archive` into
a temporary directory. Put its `src` first on `PYTHONPATH`, followed by
the current checkout, and repeat with a fresh `SYNAPSE_DATA_DIR`. Compare
per-crate JSONL keyed by site. The [compiled fixture](test_rust50.py)
covers BOM, CRLF, non-ASCII text, same-line declarations, a generic
function, a method, a shadowing callback, inactive code and deliberately
shifted coordinates. Other tests reject duplicate sites and compiler errors.
