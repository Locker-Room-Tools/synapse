# 0.9 cycle 82 · Installation and upgrade baseline

**Local replacement preserved the tested Codex setup and Go index.**
The most immediate gap is diagnostic. In both clean and upgraded
environments, a trusted workspace produced byte-identical
`synapse doctor --json` reports with the Go helper absent and active.
All 11 checks passed. Only the active installation served a verified
path. [Cycle 83](NATIVE-0.9-83.md)
distinguished these capabilities in the existing CLI check.

## Builds and isolation

The [replay](native82.py) used two fresh virtual environments, agent
homes, Synapse data directories and copies of the same single-file
[Go module](native63.py). One started with the development wheel.
The other installed the release from Git, ran both default tools,
then replaced the package in place with the development wheel while
the structural watcher was running. Each MCP check used a new stdio
server. Both builds reported 0.8.0, so the driver explicitly reinstalled
the local distribution and compared every installed Python module
with its wheel.

| Source | Python modules | Wheel SHA-256 |
| --- | ---: | --- |
| v0.8.0 at `99a123c` | 101 | `5328467f2f7d8c6bf334f9b213fdc1f7cccab58d2046aa4d5e3786081c34a143` |
| Development worktree | 117 | `d0278b55a5753be324e24470228dff2416b99c0e26760e593897a11f43f5d143` |

Keep setup fixtures outside the checkout. A preliminary v0.8.0
`setup --path` inside the ignored scratch directory selected the
[enclosing Git root](../../src/synapse/core/workspace.py). The test
watcher was stopped, its generated project config removed and the
appended block removed after matching the original file and template.
The final replay checks the root before setup and uses private
temporary directories under `/tmp`.

## Agent state and index

- Without cached parsers both initial offline installs exited 2,
  listed a shortfall of 67 grammars and left the Codex home absent.
  Copying local parser binaries into the isolated caches allowed
  `install codex --offline` and `setup codex --offline` to complete.
- The global config used `synapse serve`. The project config used
  the environment's Python, module entry point and explicit root.
  Both retained an existing model setting. The two AGENTS files
  retained existing text. Subsequent comparisons included a user
  section after each managed block and an extra file in the skill.
- Package replacement alone left all captured files byte-identical.
  Repeating both commands also preserved them. The 0.8.0 templates
  and skill already matched this development build.
- In three separate conflict checks after upgrade, editing the
  global block, project block or managed skill caused the relevant
  command to exit 2 without changing any captured file. No force
  option was used.
- A separate stale-content control substituted the v0.7.0 project
  snippet and skill body with a matching manifest digest. Global
  installation refreshed the skill while leaving the old project
  block intact. Project setup then restored the current block.
  The entire captured set matched the pre-control bytes.
- The database inode, `probe.go` indexing timestamp and running
  watcher PID stayed the same across replacement and repeated setup.
  Both builds use writer contract 43. The same Start and Leaf handles
  resolved before and after the upgrade. This checks reuse on an
  unchanged file. A writer contract migration remains untested.

## Trust and provisioning

The host had Go 1.26.2. The driver activated a local copy of the
[Go helper](NATIVE-0.9-26.md) through the [managed directory](host60.py)
outside the project. Each session exposed exactly `synapse_orient`
and `synapse_inspect`. Both arms gave the same results.

| Helper available | Explicit trust | Start → Leaf |
| --- | --- | --- |
| No | No | Structural |
| No | Yes | Structural |
| Yes | No | Structural |
| Yes | Yes | Verified by go/packages |

The structural path was found in every fallback case. Checking only
`status=found` would have hidden the difference in evidence. With
both prerequisites the caller excerpt changed from `Leaf() + 0` to
`Leaf() + 1` and the verified generation changed in the same session.
The agent files stayed unchanged.

The [doctor probe](../../src/synapse/cli/doctor.py) checks for server
instructions, both tools and a nonempty orientation. These checks
establish basic navigation. Report what the fresh server advertises
without claiming any particular path is ready. Keep the optional
helper independent of installation success and project trust.

## Reproduction

Run from the worktree root on macOS arm64 with Python 3.14.4, uv,
cached dependencies, installed grammar binaries, the cached tokenizer,
both Git tags and the trusted cycle 33 Go executable used by
[cycle 64](NATIVE-0.9-64.md). The executable SHA-256 was
`f3a87db3238f1b83edfe3401d283cddea0a5f178003f1404a939489dbd1ab65f`.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/install82.XXXXXX")
  mkdir "$b/tag"
  git archive 99a123c | tar -x -C "$b/tag"
  uv build --offline --wheel --out-dir "$b/release" "$b/tag"
  uv build --offline --wheel --out-dir "$b/current"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native82 "$b" > "$b/replay.log" 2>&1
  grep -E '^(arm |wheel |structural |verified |index |managed |identical |integration )' "$b/replay.log"
)
.venv/bin/python -m pytest -q tests/cli tests/core/test_navigation_readiness.py tests/core/watch/test_project.py tests/core/watch/test_writer_contract.py tests/core/watch/test_shared.py tests/core/navigation/test_backend_path.py
```

The focused suite passed 768 tests with 19 skips and one AnyIO pytest
deprecation warning. The replay covers local wheels and generated Codex
files. It leaves registry upgrades, an actual Codex client reload,
other agents and other platforms untested.
