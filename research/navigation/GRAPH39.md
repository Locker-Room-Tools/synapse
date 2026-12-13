# Cycle 39 C · Cross-file evidence

## Python reviews

On the [twelve original reviews](DIFF38.md), direct exact/scoped pairs
rose from **24 to 39 of 62**. The remaining 23 stayed separate as hints.
All 35 production change labels matched, with no extra direct pairs and
zero hits on 84 unrelated CLI controls. Combined replies grew from 9,337
to 9,510 estimated tokens. Reproduce with the [cycle 38
commands](DIFF38.md#reproduce) on baseline `6304047` and this revision,
using each checkout's own `src` and review prototype.

| Reason for the original hint | Pairs | Evidence |
| --- | ---: | --- |
| Unrelated module replacement | 15 | Five `run_watch_foreground` at `8e0e516`, ten `read_watch_status` at `c0590cf` |
| Import root outside workspace root and src | 12 | `e7a67d2` imports `check_alias_collision` from the nested workflow directory |
| Target itself patched in file | 4 | `92edf38` patches `daemon.start_detached_watch` |
| Re-export in file with patches | 3 | One via watch at `8e0e516`, two at `c0590cf` |
| Local import | 2 | `c0590cf` test_branch_snapshots.py:259 and test_watch_core.py:1248 |
| Only called in nested helper | 2 | test_work_slots.py:34 at `8e0e516`, test_idle.py:55 at `07ad4e9` |

Count one pair per test path, test name and target leaf. A pair with a
local import or only a nested helper takes precedence over file-wide
guards. The holdout `c78710e` gained the same ten status pairs again
(52 direct, seven hints). It supplies no additional independent wins.

The [resolver](../../src/synapse/core/indexing/python_imports.py) saw
`monkeypatch.setitem(sys.modules, "_winapi", ...)` in test_watch_core.py
and blocked the entire file. A literal top-level module key now joins the
existing patch veto list. Only unrelated from-imports remain eligible.
Dynamic keys, dotted keys and other direct uses of `sys.modules` still
block the file. The check is syntactic. Runtime mutations through unknown
aliases remain outside the proof.

On a clean `6304047` tree, upgrading an existing index to writer 30 and
extractor 21 increased scoped Python invocations from 5,930 to 6,031,
all 101 additions in test_watch_core.py, with zero losses. Compare
caller file, line, byte column, name and target file, line and name.
All additions matched top-level from-imports, declaration lines and
CPython 3.14.4 global or name loads. Forced indexing gave the same rows.
[Parity tests](../../tests/core/indexing/test_python_import_evidence.py)
cover both incremental writers.

## Go and Rust

[Compiler join](compilers/cross_file.py) on fresh local indexes. Every
returned cross-file reference in this sample was neutral. None supplied
an invocation. A hit means a unique-name candidate was a function in
the compiler target file whose range included its declaration line.

| Package | Sites | Hit | Wrong | Ambiguous | Unresolved | No row |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| encoding/json | 22 | 15 | 0 | 7 | 0 | 0 |
| encoding/xml | 10 | 10 | 0 | 0 | 0 | 0 |
| path/filepath | 14 | 7 | 0 | 7 | 0 | 0 |
| archive/zip | 8 | 6 | 0 | 2 | 0 | 0 |
| net/http | 132 | 106 | 0 | 26 | 0 | 0 |
| Tokio 1.54.1 | 312 | 73 | 5 | 99 | 24 | 111 |
| serde_json 1.0.154 float_roundtrip | 36 | 24 | 0 | 7 | 0 | 5 |

Go 1.26.2 on darwin/arm64 covers active same-package bare calls to
functions in another file. Imported selectors and inactive builds are
outside this sample. Rust covers local-crate free functions with a
recognized rustc 1.92 HIR signature, direct path and simple source
spelling. It excludes method dispatch and macro-expanded call spans.
No row means the indexed site did not join at the leaf byte column.
Neither sample measures overall recall or checks caller ownership.

In Tokio, three `spawn_mandatory_blocking` sites in io/blocking.rs:86 and
fs/file.rs:830,910 pointed to fs/mocks.rs:147. Rustc selected
runtime/blocking/pool.rs:257. Two `current_task_id` sites in
runtime/task/id.rs:46,59 pointed to a field around runtime/context.rs:50
instead of the function at line 164. Keep name matches neutral. Next
check Go package candidates against local shadows, test files and build
constraints. For Rust, compare the active module and re-export chain
against test configurations before trusting a target.

Use fresh copies of each Go package including its subdirectories.
For Rust, follow [the existing driver setup](RUST13.md#reproduction),
including indexing each source copy. Match compiler inputs to the
indexed sources. The join does not validate dump freshness.

```sh
export GOPROXY=off GOTOOLCHAIN=local SYNAPSE_NO_IGNORE_BOOTSTRAP=1
d="$(mktemp -d)"
export SYNAPSE_DATA_DIR="$d/data"
for p in encoding/json encoding/xml path/filepath archive/zip net/http; do
  mkdir -p "$d/$p"
  cp -R "$(go env GOROOT)/src/$p/." "$d/$p/"
  python -m synapse index "$d/$p" --force
  go run research/navigation/compilers/go_calls.go -package "$p" -sites > "$d/$p.tsv"
  python -m research.navigation.compilers.cross_file "$d/$p" "$d/$p.tsv"
done
python -m research.navigation.compilers.cross_file "$tokio_root" "$tokio_dump.hir"
python -m research.navigation.compilers.cross_file "$serde_root" "$float_dump.hir"
```
