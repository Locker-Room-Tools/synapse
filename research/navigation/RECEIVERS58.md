# Cycle 58 · Rust fields and Go function results

[Two receiver rules](receivers58.py) recovered **278 verified paths** on the
[frozen corpus](FLOWS53.md#reproduce). Keep both offline. Hashbrown accounts
for 249 of the gains, and a separate Rust control produced a wrong target.
All three Go sites came from chi.

| Language | Proposed sites | Compiler matches | No label | Verified paths before → after | Fewer reply tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rust, 12 crates | 242 | 192 | 50 | 19 → 279 of 2,446 | 453,534 |
| Go, 3 projects | 3 | 3 | 0 | 1,105 → 1,123 of 1,164 | 13,336 |

All changes were from `not-found` to verified `found`. Rust gained 249
answers in hashbrown, seven in memchr, three in matchit and one in base64.
Go gained 18 in chi. These are full replays, including routes that may need
several new edges. [Cycle 57](GAPS57.md) counted one-edge opportunities.
Reply savings depend on the replay client's fallback policy. Even without
status changes, once_cell cost 80 more tokens.

## Selection without compiler data

Reparse indexed files and require a weak reference at a direct method
call in the indexed caller. Skip nested closures. Count a site by file,
line and UTF-8 byte column.

- **Rust** starts from a top-level impl with a self parameter and follows
  named fields from `self`. Look up the first field in the caller's file,
  since hashbrown declares `VacantEntry` in both map.rs and table.rs.
  Strip references and generic arguments, skip field types named by
  struct type parameters and require one top-level struct per subsequent
  type name across the workspace. Require one inherent receiver method in
  the final struct's file. Reject an observed trait implementation with
  the same receiver spelling and method. In hashbrown, `src/map.rs:4792`
  follows `self.table.table` through HashMap to `RawTable::insert`.
- **Go** accepts `Make().Method()` when the inner identifier already has
  an exact or scoped invocation to a non-generic function with one bare
  named result. Require one method for that result in the caller's package
  and directory. In chi, `Chain` returns `Middlewares`. The proposals in
  mux.go were `HandlerFunc` at 209 and 229 and `Handler` at 444. The
  [controls](test_receivers58.py) include a shadowing parameter and a
  multiple-result function.

## Evidence and counterexample

Compare each site against the frozen compiler caller and target. Go uses
file and byte offset. Rust reuses the [declaration matcher](flows53.py)
for name, kind, file, end and compatible start. No labelled proposal
disagreed. The 50 missing labels include 46 in hashbrown, two in smallvec
and one each in bytes and matchit. The corpus cannot establish precision
on those sites. Two additional hashbrown calls in closures at
`src/set.rs:1949,2018` had a compiler target but no compiler caller.
The closure guard excludes them.

The [Rust trait control](test_receivers58.py) gives A an inherent
`run(&mut self)` returning 1 and a trait `run(&self)` returning 2. I
compiled and ran it with rustc 1.92.0. The field call returned 2 and
the explicit inherent call returned 1. The guard abstained. Replacing
`impl Trait for A` with `impl<T> Trait for T` produced the same runtime
results, but the probe picked the inherent method at line 2. The guard
sees T instead of A. This counterexample is outside the frozen data.
Imports, conditional builds and external implementations also remain
unproven. Test independent Go packages and build constraints next.
Rust needs stronger evidence for method selection before promotion.

## Reproduce

Use the original per-crate Rust JSONL and per-project Go `.sites` inputs
from [cycle 53](FLOWS53.md#reproduce). Repeat for each root with the
grammars, tokenizer and dependencies cached locally.

```sh
mkdir -p .ai/data
SYNAPSE_DATA_DIR="$PWD/.ai/data" PYTHONHASHSEED=0 \
  uv run --offline --frozen --extra dev --extra events --with tiktoken==0.14.0 \
  python -m research.navigation.receivers58 "$language" "$root" "$sites"
```

The script uses a temporary index, runs the [original replay](flows52.py)
and promotes **all** proposals there to scoped invocations, including sites
without labels. It repeats the same tasks after the update when any
proposal exists. Replay verification checks physical endpoints and line
on every hop. This experiment measures neither live indexing costs nor
the effect of edits on incremental invalidation.

## Cycle 60 · Conditional Go methods

On Go 1.26.2 darwin/arm64, a factory returned A embedding Base. Base.Run
returned 1. A direct A.Run in a file gated by `//go:build extra` returned
2. With GO111MODULE=off, GOPROXY=off and GOTOOLCHAIN=local, `go run .`
printed 1 and `go run -tags=extra .` printed 2 for the same Make().Run()
expression. The original offline rule always selected the override.

The probe now excludes callers, factories and target methods in test
files and files with recognized build directives or platform suffixes.
The three regression cases cover the extra tag, a Linux suffix and a
test-only override. This conservative filter still lacks a complete
build configuration, including cgo.

Repeating the Go replay above preserved all three compiler matches
and the 18 additional verified paths in chi (189 tasks). Cobra (312)
and pflag (663) showed no change. Total savings remained 13,336 reply
tokens. The installed resolver never used this proposal.
