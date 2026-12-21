# 0.9 cycle 119 · Release integration

The local release branch starts at main `b3d67c4`. It includes the
[cycle 118 candidate](NATIVE-0.9-118.md#public-release-decision) and
the site and CLI changes on main. The source worktree remains available
with its original index and local edits.

## Reconciliation

Checked 1,121 tracked inputs and 134 additions from the development
worktree. Eight files had edits on both sides. Only the changelog needed
manual reconciliation. The [0.9.0 notes](../../CHANGELOG.md) keep the
website and CLI updates alongside the upgrade instructions. Reviewed
the combined README, three guides, CLI entry point and tests, and CI
workflow. The package and lock now both specify 0.9.0.

The first website build exposed broken links in the new guides. The
renderer understood repository links from nested guides but left
`../research/`, `../backends/` and `../src/` relative to the deployed
page. Updated the [renderer](../../site/astro.config.mjs) and added
[generated page checks](../../site/test/site.test.mjs). Verified all
86 references from top-level guides against the candidate files and
headings. GitHub links to new files will resolve on main after merge.

## Local checks

- macOS, Python 3.12.13, release test job with the dev extra. Ruff
  lint and formatting passed. Mypy checked 260 files. Pytest passed
  3,062 tests with 24 skips and 93.36% coverage. AnyIO emitted one
  warning about a pytest alias scheduled for removal.
- Node 24.20.0, clean Astro cache. Static checks passed. All ten site
  tests passed with 25 published releases and again with a simulated
  0.9.0 entry. The current build omitted the candidate release page.
  The simulated build showed it on the overview and included both the
  upgrade instructions and Quick start link in its notes.
- Built the wheel with the merged README. Set both plugin manifests
  to 0.9.7 and the [shared pin](../../plugins/synapse/requirements.txt)
  to SHA-256 `6f976cb704c0a5ad9f6623fb6c4d763f8b0c00129e86fd25c04f52c2b60900e9`.
  Building from the sdist produced the same wheel. Checked version,
  extracted notes, archive contents, launcher modes and line endings,
  wheel RECORD, 135 query files and managed skill parity.
- The fresh wheel install passed the CLI previews and dependency check,
  verified 68 grammars and indexed 689 files with 14,111 symbols.
  The locked dev and events audit passed after retrying a registry
  timeout. It skipped the editable project.
- Replayed [both offline upgrades](native118.py) with the public 0.8.0
  wheel and two projects. Old shared sessions blocked startup with
  clients connected and after both clients exited. Stopping the old
  sessions restored both projects. Original handles saw new edits and
  writer 44 rejected the two older requests in the rolling upgrade.
- [Launcher checks](plugin110.py) passed for upgrade, a fresh runtime
  and offline reuse with an empty uv cache. The first 0.8.0 grammar
  download timed out and succeeded on retry. The empty-profile Codex
  run then spent over two minutes downloading Python. Treat a fully
  cold start as unverified. With Python 3.12.13 and grammars staged in
  a fresh profile, [Codex 0.177.4 and Claude Code 2.1.337](clients111.py)
  installed plugin 0.9.7 from local catalogs and listed both tools.
  The constrained local wheel matched the committed pin. These checks
  used no model inference.

## Release decision

Proceed to the [release PR](../NEXT.md#09-cycle-120--release-pull-request).
The local results leave the Ubuntu matrix, Windows shards, native
plugin checks, dependency audit, packaging and Pages jobs on the reviewed
commit open. Recheck the pin if any wheel input changes. The repository
catalogs will require the published wheel for new installs. Verify its
digest and both public installation paths before announcing the plugins.
No remote branch, tag or package was published in this cycle.
