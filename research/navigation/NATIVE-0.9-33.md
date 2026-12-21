# 0.9 cycle 33 · Trusted Python projects

The installed stdio server verified a two-hop call in idna 3.18 from
an empty index. After an edit it returned the new source first and then
the shifted call site in a new generation. The [fixture](native32.py)
from the [explicit Pyright trial](NATIVE-0.9-32.md) passed eight
generations through the same wheel.

## Selection and input boundaries

The [selector](../../src/synapse/core/watch/project.py) requires a host
grant for the exact canonical root and one root pyrightconfig.json.
The [adapter](../../src/synapse/core/semantics/pyright.py) checks the
external interpreter, Node, package metadata and supported configuration.
The startup probe checks the external Pyright CLI version against 1.1.414.
The server uses its own interpreter for analysis. Host tools and installed
packages must remain stable for the session.

The monitor captures .py, .pyi and the root configuration. It skips .git
and `__pycache__` directories and shares the TypeScript limits of 2,048
files and 8 MiB per capture. The accepted JSON config specifies the
interpreter's major and minor version. It can also set basic checking,
local extraPaths and stubPath. Configured directories must be present
in the captured tree. Candidate additions and removals participate in
the snapshot even when the caller's bytes do not change.

An absent helper, parent-only grant, competing TypeScript manifest,
pyvenv.cfg, linked source, external search path, venv setting and config
inheritance each preserved the structural handshake in the replay.
Unit checks also cover a mismatched host version, incompatible CLI,
linked directory, nested config, .pth files, native extensions, missing
inputs and the byte limit. A new .venv during an active session withdrew
the verified graph. Removing it allowed automatic recovery.

The worker uses a temporary copy and does not import the project to
discover symbols. The fixture's sitecustomize marker stayed absent.
The installed server neither provisions the tools nor installs project
dependencies. A trusted external environment remains a prerequisite.

## Real package

The [replay](native33.py) copies the published idna package, excluding
bytecode caches, into a temporary directory. It adds a basic root
pyrightconfig.json matching the host. This tests the package sources,
without the upstream repository's build or test environment.

Orient supplied handles for `_is_script` in idna/core.py line 58 and
`intranges_contain` and `_encode_range` in idna/intranges.py lines 40
and 32. Inspect received only the endpoints and returned both hops
with verified Pyright provenance at lines 59 and 42.

The harness wrapped the call at line 59 in `bool(...)` in the copy.
The previous graph immediately became unavailable. The new path had
a different generation and the first call moved from column 12 to 17.

| Run | Save to visible source, ms | Save to verified path, ms |
| --- | ---: | ---: |
| 1 | 104.1 | 741.6 |
| 2 | 84.5 | 1,046.2 |

Both source reads met the 300 ms structural ceiling on this setup.
These wall times include client polling and are individual observations.
They do not estimate tail latency or the distribution across projects.

## Fixed controls

The trusted and structural clients exposed identical tool schemas and
initial orientation results. The trusted handshake retained the existing
26-token coverage note with o200k_base.

| Generation | Change | Selected implementation |
| ---: | --- | --- |
| 1 | Initial import | blue |
| 2 | Re-export only | green |
| 3 | extraPaths only | red |
| 4 | Remove library.pyi | red, plus the library.py implementation |
| 5 | Restore library.pyi | red, library path withheld |
| 6 | Repair missing module import | red |
| 7 | Restore original search path | green |
| 8 | Remove unsupported .venv | green |

Each generation verified `entry → bridge → work` and the implementation
of `convert`. The client rejected routes to the other two implementations,
the two overload declarations, protocol and union methods, decorated
function and nested callback target. The caller bytes stayed identical.
A broken import withheld evidence through repeated requests. The explicit
cycle 32 replay also passed its CPython controls and late-answer check.

A wrapper passed the real CLI probe and stalled each language server.
Editing the configuration cancelled the first process group. Closing
stdio stopped the replacement. The independent structural client
continued to return the same response. A fresh trusted session selected
red with a new generation.

## Reproduction

Use a POSIX host, the worktree development environment with events,
the installed Python grammar and a separate wheel environment with
watchfiles. Use matching Python versions in both environments. This
run used CPython 3.14.4 and Node 26.13.0. Set PYRIGHT to the external
Pyright 1.1.414 npm package directory and IDNA to the installed idna
3.18 package directory. The harness provisions its temporary data
directory before starting the trusted client.

```sh
uv run --offline --no-sync --with tiktoken==0.14.0 python -m research.navigation.native33 \
  "$WHEEL_PYTHON" "$(command -v node)" "$PYRIGHT" "$IDNA"
.venv/bin/python -m pytest -q tests/core/watch/test_project.py tests/core/semantics/test_pyright.py
```

The same wheel passed the installed [Go](NATIVE-0.9-26.md),
[Rust](NATIVE-0.9-27.md), [C#](NATIVE-0.9-29.md) and
[TypeScript](NATIVE-0.9-31.md) controls.
Ruff and strict mypy passed. The full tests and research/navigation
run passed 3,200 tests with 20 skips and one AnyIO pytest deprecation
warning.

## Decision

Keep selection narrow. Projects with their own interpreter environment,
broader config, methods and dynamic dispatch still need independent
evidence. The [next cycle](../NEXT.md#09-cycle-34--coverage-across-five-languages)
will separate project eligibility from call coverage across all five
languages before widening support.
