"""The cold source preview hands off to the usual, verified navigation snapshot."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from synapse.core import lifecycle
from synapse.core.config.ignore_presets import bootstrap_project_ignores
from synapse.core.indexing import IndexStats, index_workspace
from synapse.core.lifecycle import WorkspaceNotReadyError
from synapse.core.navigation import OrientRequest
from synapse.core.workspace import db_file_path
from synapse.mcp.tools import synapse_inspect, synapse_orient
from tests.core.navigation.builders import decode_inspection

pytestmark = pytest.mark.skipif(os.name != "posix", reason="requires POSIX no-follow reads")


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "cache"))
    root = tmp_path / "project"
    root.mkdir()
    (root / "app.py").write_text("def entry(): return helper()\ndef helper(): return 42\n")
    monkeypatch.setattr(lifecycle, "_preview_builds", {})
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ())
    monkeypatch.setattr(lifecycle, "watch_writer_reason", lambda status: None)
    monkeypatch.setattr(
        lifecycle,
        "ensure_watch_daemon",
        lambda root: SimpleNamespace(
            running=True, degraded=False, backend="test", pid=1, writer_contract_version=1
        ),
    )
    monkeypatch.setattr(
        lifecycle,
        "read_watch_status",
        lambda root: SimpleNamespace(
            running=db_file_path(root).exists(),
            degraded=False,
            needs_reconcile=False,
            pid=1,
            writer_contract_version=1,
        ),
    )
    monkeypatch.setattr(lifecycle, "pid_is_running", lambda pid: True)
    return root


def test_preview_is_usable_while_one_build_runs_and_inspect_joins_it(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release = Event(), Event()
    calls = []
    original = index_workspace

    def slow_index(root: Path, *, force: bool) -> IndexStats:
        calls.append(root)
        started.set()
        assert release.wait(timeout=10)
        return original(root, force=force)

    monkeypatch.setattr(lifecycle, "index_workspace", slow_index)
    path = str(workspace)
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            first = json.loads(synapse_orient(["entry"], workspace_path=path, preview=True))
            assert started.wait(timeout=5)
            assert not db_file_path(workspace).exists()
            assert first["coverage"]["relations"] == "pending"
            match = first["matches"][0]
            assert "helper()" in match["src"]["text"]
            second = json.loads(synapse_orient(["helper"], workspace_path=path, preview=True))
            assert second["matches"][0]["n"] == "helper"
            pending = pool.submit(synapse_inspect, [match["h"]], path)
            assert not pending.done()
        finally:
            release.set()
        symbol = decode_inspection(pending.result(timeout=10))["symbols"][0]
        assert symbol["h"] == match["h"]
        assert symbol["callees"][0]["n"] == "helper"
    warm = json.loads(synapse_orient(["entry"], workspace_path=path, preview=True))
    assert warm["coverage"]["scope"] == "ranked-orientation"
    assert calls == [workspace]
    assert not lifecycle._preview_builds


def test_preview_handoff_checks_all_required_grammars(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ("python",))
    synapse_orient(["entry"], workspace_path=str(workspace), preview=True)
    with pytest.raises(WorkspaceNotReadyError, match="synapse grammars install"):
        lifecycle.ensure_navigation_ready(workspace)
    assert not lifecycle._preview_builds
    assert not db_file_path(workspace).exists()


def test_explicit_setup_can_repair_a_failed_preview(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ("python",))
    monkeypatch.setattr(lifecycle, "install_grammars", lambda: None)
    synapse_orient(["entry"], workspace_path=str(workspace), preview=True)
    assert lifecycle.ensure_workspace(workspace).initialized
    assert not lifecycle._preview_builds


def test_preview_failure_surfaces_on_join_then_can_retry(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(root: Path, *, force: bool) -> IndexStats:
        raise OSError("disk full")

    with monkeypatch.context() as scoped:
        scoped.setattr(lifecycle, "index_workspace", fail)
        synapse_orient(["entry"], workspace_path=str(workspace), preview=True)
        with pytest.raises(OSError, match="disk full"):
            lifecycle.ensure_navigation_ready(workspace)
    assert lifecycle.ensure_navigation_ready(workspace) == workspace


def test_no_preview_for_map_or_invalid_terms(workspace: Path) -> None:
    assert lifecycle.preview_if_cold(workspace, OrientRequest()) is None
    with pytest.raises(ValueError, match="at most"):
        synapse_orient(["term"] * 13, workspace_path=str(workspace), preview=True)
    assert not lifecycle._preview_builds


def test_preview_falls_back_to_indexed_orientation_without_posix_reads(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "os", SimpleNamespace(name="nt"))
    result = json.loads(synapse_orient(["entry"], workspace_path=str(workspace), preview=True))
    assert result["coverage"]["scope"] == "ranked-orientation"
    assert result["matches"][0]["n"] == "entry"
    assert not lifecycle._preview_builds


def test_concurrent_repair_renews_timeout_only_while_writing(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "NAVIGATION_REPAIR_TIMEOUT_S", 0.0)
    monkeypatch.setattr(lifecycle, "_NAVIGATION_POLL_INTERVAL_S", 0.0)
    monkeypatch.setattr(lifecycle, "navigation_repair_reason", lambda _: "no-index")
    updates = iter([1, 2, 3, 3])
    monkeypatch.setattr(lifecycle, "_build_progress", lambda _: next(updates))
    assert not lifecycle._await_concurrent_repair(workspace)
    assert list(updates) == []


def test_preview_preserves_a_racing_ignore_file(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (workspace / "pyproject.toml").write_text("")
    destination = workspace / ".synapseignore"
    original = os.link

    def publish(path: str, target: Path) -> None:
        destination.write_text("app.py\n")
        original(path, target)

    monkeypatch.setattr(os, "link", publish)
    assert bootstrap_project_ignores(workspace) is None
    assert destination.read_text() == "app.py\n"


def test_preview_honors_existing_project_json_ignores(workspace: Path) -> None:
    (workspace / "pyproject.toml").write_text("")
    config = workspace / ".synapse/config.json"
    config.parent.mkdir()
    config.write_text('{"ignored_directories":["private"]}')
    assert bootstrap_project_ignores(workspace) is None
    assert not (workspace / ".synapseignore").exists()
    assert json.loads(config.read_text()) == {"ignored_directories": ["private"]}
