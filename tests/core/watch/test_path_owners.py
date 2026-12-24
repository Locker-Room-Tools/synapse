"""A host can approve one fixed pair without enabling implicit discovery."""

import os
from collections.abc import Mapping
from pathlib import Path
from queue import Queue
from threading import Event
from unittest.mock import patch

import pytest

from synapse.core.semantics import Evidence, Snapshot
from synapse.core.watch import PathOwners, SemanticWorkspace, approved_workspace, project_workspace
from synapse.core.watch.project import _inputs
from synapse.core.watch.typescript import Project

PAIR = ("go.mod", "tsconfig.json")
TRUST = "SYNAPSE_TRUSTED_WORKSPACE"


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve() / "module"
    root.mkdir()
    for name in PAIR:
        (root / name).touch()
    monkeypatch.setenv(TRUST, str(root))
    return root


def test_only_explicit_pair_and_exact_grant(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with patch("synapse.core.watch.project._provider") as probe:
        assert project_workspace(root) is None
        for invalid in (
            (),
            ("go.mod",),
            ("go.mod", "go.mod"),
            ("../go.mod", "tsconfig.json"),
            (*PAIR, "Cargo.toml"),
        ):
            assert approved_workspace(root, invalid) is None
        for grant in ("", str(root.parent), str(root / "child")):
            monkeypatch.setenv(TRUST, grant)
            assert approved_workspace(root, PAIR) is None
        probe.assert_not_called()


def test_overlap_blocks_both_before_probing(root: Path) -> None:
    with (
        patch("synapse.core.watch.project.TS_LANGUAGES", ("go", "tsx")),
        patch("synapse.core.watch.project._provider") as probe,
    ):
        group = approved_workspace(root, PAIR)
        assert group and group.owners == {"go": None, "tsx": None}
        probe.assert_not_called()


def test_missing_owner_retains_claim(root: Path) -> None:
    (root / "go.mod").unlink()
    with patch("synapse.core.watch.project._provider", return_value=None) as probe:
        group = approved_workspace(root, PAIR[::-1])
        assert group and group.owners == {"go": None, "typescript": None, "tsx": None}
        probe.assert_called_once_with(root, "tsconfig.json", paired=True)


@pytest.mark.skipif(os.name != "posix", reason="POSIX discovery and symlinks")
def test_capture_still_checks_own_boundary(root: Path) -> None:
    for name in PAIR:
        assert name in _inputs(root, name, paired=True)
        with pytest.raises(ValueError):
            _inputs(root, name)
    assert "tsconfig.json" in Project.scan(root, paired=True).tree
    nested = root / "child"
    nested.mkdir()
    (nested / "tsconfig.json").touch()
    with pytest.raises(ValueError, match="Nested"):
        Project.scan(root, paired=True)
    with pytest.raises(ValueError, match="nested"):
        _inputs(root, "tsconfig.json", paired=True)
    (root / "go.mod").unlink()
    (root / "go.mod").symlink_to(root / "tsconfig.json")
    with pytest.raises(ValueError):
        _inputs(root, "go.mod", paired=True)


def test_cancel_every_owner_before_join(root: Path) -> None:
    started: Queue[Event] = Queue()
    released: Queue[bool] = Queue()
    tokens: list[Event] = []

    def pending(
        snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        started.put(cancel)
        if cancel.wait(10):
            released.put(all(token.wait(3) for token in tokens))
        return {}

    def monitor(*languages: str) -> SemanticWorkspace:
        return SemanticWorkspace(
            root,
            provider=languages[0],
            version="1",
            path_languages=languages,
            inputs=lambda: ("build", {"file": b""}),
            produce=pending,
        )

    go, ts = monitor("go"), monitor("typescript", "tsx")
    group = PathOwners(root, {"go": go, "typescript": ts, "tsx": ts})
    with group.watch(events=False):
        tokens.extend(started.get(timeout=5) for _ in range(2))
    assert released.get(timeout=1) and released.get(timeout=1)
    assert go.current() is ts.current() is None
    with ts.watch(events=False):
        with pytest.raises(RuntimeError, match="already running"), group.watch(events=False):
            pytest.fail("partial startup")
        assert not go._running and ts._running
