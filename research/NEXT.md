# Starting 0.9.0

Cycle 80 shipped [0.8.0](https://github.com/Locker-Room-Tools/synapse/releases/tag/v0.8.0)
at `99a123c`. Use that tag as the comparison baseline. The next cycle is
**81**. The first experiment below is a recommendation. No feature or
release date has been agreed for 0.9.0.

## First ten minutes

Start in a worktree containing this file. Check `git status -sb` and
`git merge-base --is-ancestor 99a123c HEAD`. A directory called
`synapse` or a local branch named `main` can point at a much older
checkout. Keep unrelated worktree changes intact. For a second session
use a separate worktree from this commit and a separate data directory.

Read [AGENTS.md](../AGENTS.md) and this page. Pick the relevant report
below. The [roadmap](ROADMAP.md) is a history in reverse order. Older
plans, [branch assignments](COORDINATION.md) and release gates are historical.

From the repository root on macOS or Linux with Python 3.12+ and uv, run

```sh
uv sync --locked --extra dev --extra events
export SYNAPSE_DATA_DIR="$PWD/.ai/session-data"
.venv/bin/synapse grammars install
.venv/bin/python -m pytest -q research/navigation/test_review58.py tests/core/watch/test_shared.py
```

These tests use generated fixtures. They need no saved A/B logs or
external repositories. The Git review prototype requires POSIX.
Use the worktree interpreter to test changes. A client running the
installed release cannot exercise uninstalled changes. Give Synapse
the actual worktree root when navigating from a different session.

## Proposed cycle 81 · Git review and related tests

**Question.** On Linux without copy-on-write cloning, when is reusing
the live index faster than rebuilding a private review index? Does
either approach delay updates or return stale evidence?

- [Git review](navigation/DIFF50.md) is a standalone research server.
  It maps staged, unstaged and visible untracked changes to declarations,
  opens both sides and follows test paths. It has no production MCP entry.
  Use a disposable trusted Git fixture. Start with
  [the worker](navigation/review_worker.py) and
  [the checkpoint probe](navigation/test_review58.py).
- [Quiet reuse](navigation/DIFF57.md) helped on APFS. Under sustained
  writes [ordinary copies](navigation/DIFF58.md) verified **0/24**.
  Limiting staged bytes reduced copying by 59%. The open case is
  intermittent edits on a real non-cloning filesystem.
- First reproduce quiet and continuous writes. Add spaced edits, compare
  the current worker with a forced private rebuild on the same input,
  and record actual clone support. Include WAL checkpoints, a growing
  WAL, cancellation and a first writer switching journal modes.
- Report time to the first useful answer, CPU, peak memory, bytes staged,
  accepted copies, writer delay and cleanup. Compare changed lines and
  direct and indirect test witnesses with a clean build for the same
  snapshot. On drift require rejection or refresh. Check the original
  database and watcher after every run. Do not treat an omitted path
  as evidence of no affected tests.
- Keep this offline if accuracy, cleanup or writer isolation is uncertain.
  If copying fails or costs more, test a direct rebuild under contention.
  [Review paging](navigation/DIFF42.md) and [accuracy](navigation/DIFF44.md)
  are separate evidence. Windows cleanup and test recall remain open.

## Other directions

These cover the [eight existing tracks](ROADMAP.md#active-backlog--agent-navigation-and-engine-performance)
and the original engine, context and navigation ideas. Pick one variable
at a time.

| Area | Shipped or measured | Open test |
| --- | --- | --- |
| Engine · 1 | [Warm reads and grouped counts](engine/PROFILE58.md), [ranking and packing](benchmarks/TRIAL75.md#ranking-cost) | Profile 0.8.0 first. Split readiness, SQL, parsing, projection and serialization. For internal speedups require byte parity, CPU, p50/p95 and disk/write costs. [Cold indexing](ROADMAP.md#e-engine-performance) remains separate. |
| Watch · 2, 7 | [Shared automatic host](../docs/installation.md#shared-automatic-watcher) on macOS/Linux. Native events are opt-in. [Stress history](engine/CYCLE39.md) | Compare polling and events on mixed roots. Track edit-to-visible latency, idle CPU, memory, starvation, missed notifications and clean rebuild parity. |
| Git branches · 8 | [Branch snapshots and worktrees](../docs/installation.md#worktrees-branch-switches-and-index-cleanup) already ship. Each worktree has its own index. | Test narrower reconciliation against a full crawl with untracked files, staged changes, ignored paths, rebases, conflicts and deleted worktrees. |
| Graph · 6 | [Compiler paths](navigation/FLOWS55.md) and [failure breakdown](navigation/MISSES56.md) separate missing edges from selection and traversal. | Recheck [C#](navigation/CS58.md), [Go and Rust](navigation/RECEIVERS58.md) on independent projects with negative controls. Preserve counterexamples. Use [pinned slices](benchmarks/PRIMARY.md) for C, C#, Go and Rust alongside Python and TS. Broader language sweeps can follow. |
| Context · 5 | [Token ledger](TOKEN_SAVINGS.md) separates reply cost from interaction cost. The 25–35% task-input target is still open. | Measure repeated evidence across turns including new request fields, recovery after context loss, stale handles and displaced source. Keep a deterministic size limit. |
| Evaluation | [Fixed paired protocol](benchmarks/CODEX_AB.md#fixed-paired-blocks) and [free starts](benchmarks/TRIAL79.md) | Grow a pinned 50–100 task suite across projects with held-out controls. Include wrong confident claims, exact sites, time to evidence, manual reads and calls. |

## Decisions worth carrying forward

- [0.8.0 navigation](../docs/tools.md) already includes line windows,
  Python snippets, call paths, TypeScript registration lookup, packed
  orientation and optional compact pairs/triples. The default profile
  still exposes two tools. Keep internal identities stable.
- [Go path replay](TOKEN_SAVINGS.md#go-paths-from-rc2-to-rc4) saved
  51.24% of reply tokens on a specific workload. [Combined navigation](benchmarks/TRIAL68.md)
  saved 10.54% of visible exchange against RC4. Do not add these rates.
- [Declaration hints](benchmarks/TRIAL78.md) saved 15.51% and 10.14% on
  targeted questions. [Free starts](benchmarks/TRIAL79.md) cost 1.97%
  and 6.22% more. Neither solver cited added rows. Keep hints offline.
  Repeated [orientation](navigation/ORIENT58.md) sometimes recovers
  essential handles. [Short numeric handles and filtered siblings](TOKEN_SAVINGS.md#other-proposals)
  failed identity or evidence checks.
- Use fixed numerical task order and alternating assignments, reversing
  the second block. No randomized scheduling. Compare one variable,
  judge blind before joining, and report Sol and Astra separately.
  The [A/B skill](../.agents/skills/ab-eval/SKILL.md) describes the runner.
  Historical transcripts, scratch databases and corpora under `.ai/`
  are local. Recreate inputs from pinned revisions before claiming replay.

Record the baseline, commands, outcome, limitations and next decision in
[ROADMAP.md](ROADMAP.md). Update [TOKEN_SAVINGS.md](TOKEN_SAVINGS.md) for
cost evidence. Keep raw runs and private paths out of commits.
