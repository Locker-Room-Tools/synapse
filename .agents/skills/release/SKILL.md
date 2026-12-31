---
name: release
description: Cut a Synapse release matching the tag-driven GitHub workflow — changelog section, version bump, uv.lock, tag gates. Use when asked to release, publish, bump the version, or prepare a release PR.
---

# Cut a release

Pushing a version tag runs `.github/workflows/release.yml` and publishes to
PyPI and GitHub. Merging a PR does not publish a package. Only push a tag
when the maintainer has authorized that specific publication.

## 1. Prepare the branch

1. Fetch the latest branches and tags. Start with a clean worktree and green CI.
2. Cut `release/X.Y.Z` from the chosen `origin/dev` commit. Keep feature work
   on `dev`. For an urgent stable fix, cut `hotfix/X.Y.Z` from `origin/main`.
3. Prepare the package version in `pyproject.toml`, run `uv lock`, and commit
   both files together. For a candidate use `X.Y.ZrcN` on the same
   `release/X.Y.Z` branch. Never put the RC suffix on the branch name.
4. Add a non-empty dated `## [X.Y.ZrcN] - YYYY-MM-DD` or `## [X.Y.Z] - YYYY-MM-DD`
   section in `CHANGELOG.md`. Cover the changes since the previous candidate
   for an RC. For stable releases summarize the entire release, keep previous
   candidate entries and clear only the shipped items from `[Unreleased]`.
5. Commit as `chore(release): prepare X.Y.Z`, push the branch, and run the
   checks below. Keep the promotion PR in draft while testing candidates.

## 2. Publish and synchronize

- **Candidate** — after checks, tag the exact current remote tip of
  `release/X.Y.Z` as `vX.Y.ZrcN`. Wait for Release before advancing the
  branch. The site uses the published notes until the branch reaches main.
- **Stable or hotfix** — finalize the stable version, wait for the promotion
  PR checks and merge into `main` with a merge commit. Tag the resulting
  current `origin/main` commit as `vX.Y.Z`. Never tag the pre-merge head.
- Fetch before tagging. Confirm the remote tip matches the tested commit,
  then push only that tag. Monitor Release, PyPI, GitHub Releases and Pages.
  If publication fails, check what already shipped before retrying. Never
  move a published tag.
- Merge `main` back into `dev` by PR. Carry urgent fixes into active release
  branches as well. Keep the target's planned version and new changelog
  entries when resolving conflicts. Retire short-lived branches after sync.

## 3. Workflow gates to pre-check before tagging

- **Tag/version match** — the tag must equal the `pyproject.toml` version exactly.
- **Release notes extraction** — the workflow awk-extracts the `## [X.Y.Z]` section from
  `CHANGELOG.md` and exits 1 if the section is missing or empty. (Known precedent: the 0.5.5
  release commit omitted its section, which would fail `v0.5.5` — add the section before
  tagging.)
- **Wheel content gate** — the built wheel must contain ≥100 `.scm` query files, the adapter
  snippet files, and `skills/synapse-code-context/SKILL.md`. Anything packaged must live under
  `src/synapse/`.
- **Fresh-venv smoke** — `synapse --help`, `install codex --dry-run`, `init --dry-run`,
  `grammars install`, `index .`, `--version` all run in a clean venv.
- **Test job** — ruff check, ruff format --check, mypy, `pytest --cov` (grammars installed
  first).

Local pre-flight:

```bash
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest -q --cov=synapse
```

## 4. Version references

The Python package version lives in `pyproject.toml` and `uv.lock`. `src/synapse/__init__.py` reads
`__version__` from distribution metadata, and provenance, watch state, `--version`, and doctor
all consume that. Never grep-replace version strings in `src/` or `docs/`.

The Codex and Claude Code plugin versions are independent of the Python package.
When changing the plugin bundle, update both manifests under `plugins/synapse/` together.
Mirror changes to `src/synapse/skills/synapse-code-context/` in the plugin's `skills/`
directory and run `pytest tests/cli/test_plugins.py`. Check the repository catalogs
and plugin with both clients before shipping plugin changes.

For a stable release, build the versioned wheel from the final source and
README before tagging. Set `plugins/synapse/requirements.txt` to the exact
package version and wheel SHA-256. Run `uv build` again and check the hash
against the release workflow. The plugin files belong to the sdist only,
so changing the pin leaves the wheel unchanged. Bump both plugin manifests
when the pin changes. Publish the wheel before advertising the plugin.
