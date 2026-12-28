---
title: Adding a semantic provider
description: Start with one local definition, validate its source handle, and test call evidence before enabling verified paths.
---
# Adding a semantic provider

Start with one known use in a tiny trusted project. Ask the language tool
where it resolves that use. Stop at source lookup if the tool cannot also
establish an active call to a specific implementation. Check the
[language matrix](language-support.md) before adding syntax support.

## 1. Capture one use

Create a caller `Start`, a target `Leaf` and an unrelated `Peer`. Record
the use offset and expected declaration independently. Run the analyzer
against captured inputs before creating SQLite if possible. Check the
returned file and name bytes against the fixture. Record which step first
needs syntax or an index, as described in
[ADR 0002](https://github.com/Locker-Room-Tools/synapse/blob/main/docs/adrs/0002-discovery.md).

- **The provider** selects active inputs and resolves imports, overloads
  and dispatch using the language tool. Include configuration, dependency
  identity and build options in the captured files or build identity.
  Reject unknown files, malformed ranges and mismatched tool responses.
- **The structural index** supplies file hashes, declaration spans and
  enclosing symbols. Reuse existing queries. Add only missing syntax
  captures and normalized mappings. Leave resolution to the analyzer.
- **Synapse** checks freshness, binds locations to indexed identities
  and admits evidence during a read. Keep these checks in the
  [shared binder](../src/synapse/core/semantics/evidence.py#L172-L259).

In the five-provider replay, Go, C# and
TypeScript produced calls independently of SQLite. Python first selected
functions from syntax. Rust exported a reference early and needed indexed
caller and site coordinates to confirm the call. A known offset tests
resolution at that point. Measure discovery separately on unseeded files.

## 2. Open the destination

Use [Snapshot, Location and Evidence](../src/synapse/core/semantics/evidence.py#L34-L106).
Capture the project before analysis. Convert native positions against
those exact bytes to project-relative paths and half-open UTF-8 byte
ranges. Keep the original coordinates. Target the declaration **name**,
not the full declaration or a same-spelled recursive use.

Run this example from the checkout in a development environment with the
Rust grammar installed and Python assertions enabled. It simulates a definition response for the last
`leaf` in a temporary file. The fixed generation is only for this fixture.

```sh
python - <<'PY'
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_backend_target
from synapse.core.semantics import CallBatch, Evidence, Location, Snapshot
from synapse.core.workspace import db_path

with TemporaryDirectory() as directory:
    base = Path(directory).resolve()
    os.environ["SYNAPSE_DATA_DIR"] = str(base / "data")
    root = base / "crate"
    root.mkdir()
    raw = b"fn leaf() {}\nfn start() { leaf(); }\n"
    (root / "lib.rs").write_bytes(raw)
    snap = Snapshot.capture(
        root, {"lib.rs": raw}, provider="fixture", version="1", build="local", generation="1"
    )
    use = raw.rindex(b"leaf")
    site = Location("lib.rs", use, use + 4, (use, use + 4))
    target = Location("lib.rs", 3, 7, (3, 7))
    fact = Evidence(snap, site, "reference", "leaf", (target,))

    stats = index_workspace(root)
    assert not stats.failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    binding, source = inspect_backend_target(
        index, (fact,), workspace_root=root, current=lambda: snap
    )
    assert binding.handle and source and binding.gap == "unverified-site"
    batch = CallBatch.collect(snap, {("lib.rs", use): (fact,)})
    assert not batch.incoming and not batch.outgoing
PY
```

Success is silent. The internal lookup returns source without changing
ordinary navigation. In a live adapter pass `current=workspace.current`
so a generation change during inspection invalidates the reply. The
[declaration check](../src/synapse/core/semantics/evidence.py#L260-L293)
needs an installed grammar and a unique indexed declaration matching the
syntax node. A source-only prototype can stop here.

## 3. Admit calls separately

Follow [ADR 0003](https://github.com/Locker-Room-Tools/synapse/blob/main/docs/adrs/0003-admission.md).
Require the analyzer to prove a call at the original use, identify the
enclosing caller and select one active implementation. Emit `role="call"`
with the caller's declaration name as `owner`. Keep declaration-only
results separate. Never promote a reference based on its spelling.

1. Return a tuple of facts per `(site.file, site.start)`. Preserve empty
   and ambiguous groups. [CallBatch.collect](../src/synapse/core/semantics/calls.py#L24-L58)
   builds incoming and outgoing candidates. Check both directions.
2. Within `index.read_session()`, use `bind(reads, fact, current)` with
   the current snapshot. Require a matching `binding.call_site` and both
   endpoint handles. A handle alone can survive a missing site. If the
   index lacks the use, capture its position and owner through a reference
   query. Do not write analyzer resolutions into structural rows.
3. Exercise [path inspection](../src/synapse/core/navigation/inspection.py#L676-L690)
   with the published generation. Check the actual hop and
   `coverage.scope == "verified-backend-calls"`. Repeat ordinary inspection
   and confirm its structural result is unchanged.

## 4. Test failure cases before activation

Run each mutation independently, then restore the fixture and verify the
original result. Apply index mutations only to a disposable copy.

| Change | Required observation |
| --- | --- |
| Remove trust, substitute a project-local tool or remove the helper | No trusted analysis starts. Structural navigation remains available. |
| Put a non-BMP character before the use and use CRLF. Then supply a bad offset or a file outside the snapshot. | The valid span still matches. Reject the invalid result without opening unrelated source. |
| Remove the grammar, destination or caller from the indexed call fixture | Missing grammar gives `unsupported` at binding. Neither missing endpoint yields a bound call or target reply for that call. |
| Remove only the indexed use after publication | Source still opens. No edge is admitted. Check for `unindexed-site`. |
| Redirect the indexed use to Peer with `exact`, then `scoped` resolution | Both the call and its reference variant return `conflict` without a handle or edge. |
| Duplicate the target or record, omit the call owner, or mark the site inactive | No candidate in either direction. An inactive site supplies no destination. |
| Edit source, change the indexed hash, replace a dependency or advance the generation mid-read | Withhold old results. Recheck even without a file event. A late reply must never replace a newer generation. |
| Change only build membership, then restore it | Compare with the real compiler or loader. Keep unknown membership explicit and exclude unproven calls. |

For example, a PHP experiment kept all
nine PHP files fixed. Breaking the PSR-4 mapping preserved 11 source
references while Composer could load neither type. Restoring the mapping
restored both. Keep these results as references even when source is fresh.

## 5. Connect a trusted workspace

Follow [ADR 0001](https://github.com/Locker-Room-Tools/synapse/blob/main/docs/adrs/0001-activation.md)
and the [host selection rules](installation.md#verified-paths-in-trusted-projects).
Keep experimental selection in a research host until the controls pass.
For a supported project, supply [SemanticWorkspace](../src/synapse/core/watch/semantic.py#L16-L40)
with the provider name, version and supported `path_languages`.

- `inputs()` returns the build identity and bounded file bytes. Recompute
  them on refresh so changes outside the source file invalidate evidence.
- `produce(snapshot, sources, cancel)` returns grouped facts. Honor
  cancellation. Return the optional selected file set only when the tool
  establishes membership, including files with no calls. Use `None` for
  unknown membership.

Keep analysis off the structural watcher. Path inspection and supported
definition lookups consume verified calls. Preserve `stale` and `unavailable`
without substituting structural hops. No new MCP tool is needed.

## Reproduce the checks

From the repository root with development dependencies and cached grammars,
run the fast fixture and path tests without external analyzer installations.

```sh
python -m pytest -q \
  tests/core/semantics/test_rust_scip.py \
  tests/core/navigation/test_backend_path.py -m "not slow"
```

For live tools, use the [trusted project setup](installation.md#verified-paths-in-trusted-projects). Record the
revision, tool versions, fixture, discovery inputs, admitted edges and
withheld results. Report source and graph outcomes separately.
