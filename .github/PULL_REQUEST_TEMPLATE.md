## Summary

<!-- What changes, and why. -->

<!-- Target dev for normal work. Use Refs #123 here and Closes #123 on the promotion PR into main. -->

## Checklist

- [ ] Base branch follows [GitFlow](https://github.com/Locker-Room-Tools/synapse/blob/main/CONTRIBUTING.md#gitflow)
- [ ] `uv run ruff check` passes
- [ ] `uv run ruff format --check` passes
- [ ] `uv run mypy` passes (strict, no new errors)
- [ ] `uv run pytest -q --cov=synapse` passes and stays above the 85% coverage floor
- [ ] Tests added or updated under `tests/`, mirroring the package path
- [ ] `CHANGELOG.md` updated under `## [Unreleased]` if the change is user-visible
- [ ] Layering respected: `mcp` may import `core`; `core` never imports `mcp`
- [ ] No network calls added to the index, watch, query, or serving paths

## Notes for reviewers

<!-- Trade-offs, follow-ups, anything worth a closer look. Delete if empty. -->
