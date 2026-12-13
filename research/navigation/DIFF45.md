# Cycle 45 · Three missing test paths in Git review

The [six pinned reviews](review_cases.py) still have **19/22 exact or
scoped invocation chains**. The other three now have locations to check
by hand. One was already a direct name match. The new optional
[`--factories` reply](review_factories.py) found the remaining two as
unverified alternatives. It adds no edges to the index. Keep this
experiment offline.

## Why these paths stop

All three misses are in `6a561db` against its first parent.

- At `tests/core/watch/test_watch_backend.py:99` the test calls
  `watch_module._needs_sweep`. The current index offers a unique-name
  invocation. The same test file patches `import_module`, and
  `src/synapse/core/watch/backend.py` calls it. Python's
  [import binding pass](../../src/synapse/core/indexing/python_imports.py)
  treats reflection conservatively. The name disqualifies the literal
  patch exception in the test file and blocks the backend module too.
  In a diagnostic on both blobs, `_extract` emitted zero eligible call
  sites in each. Substituting `load_module` for `import_module` in
  memory restored eligibility at test lines 69 and 99 and backend
  line 124. This control only isolates the filter. It changes the code
  and cannot establish the original bindings.
- At test line 73 the receiver of `wake.wait` comes from a second
  assignment at line 69. The factory can return `EventWatchBackend`
  or `PollingWatchBackend` (backend lines 142 and 143). Both declare
  `wait`. Its choice depends on the resolved data directory as well
  as the flag. The call at line 73 remained outside the binding pass
  even in the control.
- The possible path from line 73 through `EventWatchBackend.wait`
  reaches a call to `_needs_sweep` at backend line 124. This path
  inherits the dispatch ambiguity and the local call only has
  unique-name evidence. Raising the graph or reply limits cannot
  establish either edge.

## Accuracy and cost

The [replay](review_accuracy.py) checks the changed declaration and the
file and line of every hop. It scores factory suggestions separately.
No factory candidates appeared on the other five initial pages.
No pinned label changed.

| Six reviews, original 28 source rows | Strict paths | Other pinned paths located | Calls | Reply tokens | Selector tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary review | 19/22 | 1 | 14 | 21,590 | 129 |
| Probe only the known miss at `6a561db` | 19/22 | 3 | 15 | 21,776 | 138 |
| Probe every initial page | 19/22 | 3 | 20 | 22,271 | 183 |

The targeted row is retrospective. The one productive probe cost 186
reply and 9 selector tokens. Each empty probe cost 99 and 9.
The ordinary replay still matches 317/317 Git lines for the original
selection. [Declaration recovery](DIFF44.md) still gives 37/37 labels
and 416/416 lines in 18 calls for 26,093 reply and 241 selector tokens.
The mixed checkout recovered 15/15 labels and 74/74 lines. These are
the same simulated calls and character-based estimates as cycle 44.
The CLI rebuilds its index per invocation. Timings and model reasoning
costs are excluded.

The [fixture](test_change_impact.py) pins one positive and seven
negative tests for factory dispatch. The positive produced the expected
method and helper at the first use. Six negatives produced no lead
after reassignment, parameter shadowing, a different module, a
non-call reference, a branch write or nesting. **One negative gave a
false lead** for both targets. A literal false argument selects the
other class. The syntax pass lists both alternatives without evaluating
conditions. No candidate became a strict witness. These controls do
not estimate precision in other repositories.

## Reproduce

Use Python 3.14.4, Git 2.54.0 and local grammars. Run the first two
commands in this repository. For the last pair use the same quiet
checkout, base and optional `--page` cursors, taking `snapshot` from
the compact reply.

```sh
PYTHONPATH=src python -m research.navigation.review_accuracy
python -m pytest -q research/navigation
python -m research.navigation.change_impact . --base HEAD --compact
python -m research.navigation.change_impact . --base HEAD --factories "$snapshot"
```

The optional probe uses only the hash-checked current Python bytes in
the bounded diff (32 files, 512 KiB per side), and the visible compact
targets. It matches absolute `from package import module` aliases,
direct constructor returns of local classes and simple assignments in
top-level tests. It keeps the first matching use per test, factory and
method. A target records the candidate class, compact row and optional
line of a call to a local helper. Check `coverage.limits` for a module
collision, more than four returns, the 64-site cap or whole rows lost
to the 2,400 estimated token budget. An empty reply leaves the rest
of the checkout and unsupported bindings unresolved.

## Before MCP

- Test branch selection, rebinding, import collisions, inherited
  methods and unchanged tests on independently labelled changes.
  The false lead rules out treating factory suggestions as call paths.
- Measure filtered checkouts, omitted files, concurrent edits and
  nested declarations. The current CLI assumes a quiet checkout,
  compares raw bytes and cannot resume entire omitted files.
- Bound Git subprocess work and output before serving requests.
  Measure repeated invocation latency against a warm read snapshot.
  Keep the existing two-tool surface during these tests.
