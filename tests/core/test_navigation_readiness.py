"""Navigation readiness: queryable AND semantically current, repaired only when not.

`WorkspaceState.READY` covers metadata and daemon health only. Because the reference
fingerprint includes the schema version, a workspace can migrate its SQLite schema and
keep relations produced under older extraction semantics, so a READY workspace can serve
stale evidence indefinitely. These tests pin the complete decision and its cost.
"""

import json
import sqlite3
from contextlib import closing
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from tree_sitter_language_pack import downloaded_languages

from synapse.core import lifecycle
from synapse.core.index import SymbolIndex
from synapse.core.indexing import REFERENCE_FINGERPRINT_KEY, index_workspace
from synapse.core.lifecycle import (
    WorkspaceNotReadyError,
    ensure_navigation_ready,
    navigation_repair_reason,
)
from synapse.core.watch.supervisor import WatchAlreadyRunning, WatchLock
from synapse.core.workspace import db_file_path
from synapse.mcp.tools import synapse_inspect, synapse_orient


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "synapse-data"))


def _watch(state: str) -> SimpleNamespace:
    return SimpleNamespace(
        running=state != "stopped",
        pid=42,
        degraded=state == "degraded",
        needs_reconcile=state == "initializing",
    )


def _healthy(
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_exists: bool = True,
    state: str = "ready",
    missing: tuple[str, ...] = (),
    stale: bool = False,
    writer_reason: str | None = None,
    handle_reason: str | None = None,
    indexed_languages: tuple[str, ...] = ("python",),
) -> None:
    """Pin every readiness probe so a test states exactly one condition."""
    monkeypatch.setattr(
        lifecycle, "db_file_path", lambda root: root / ("index.sqlite" if db_exists else "absent")
    )
    monkeypatch.setattr(lifecycle, "pid_is_running", lambda pid: state != "dead")
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: missing)
    monkeypatch.setattr(
        lifecycle,
        "read_metadata",
        lambda root: (
            None if state == "uninitialized" else SimpleNamespace(languages=indexed_languages)
        ),
    )
    monkeypatch.setattr(lifecycle, "read_watch_status", lambda root: _watch(state))
    monkeypatch.setattr(lifecycle, "watch_writer_reason", lambda status: writer_reason)
    monkeypatch.setattr(
        lifecycle,
        "index_maintenance_reason",
        lambda path, **kwargs: "stale-references" if stale else handle_reason,
    )


def _trusted_writer_and_handles(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the writer and handle probes for tests that state a different condition."""
    monkeypatch.setattr(lifecycle, "read_metadata", lambda root: SimpleNamespace(languages=()))
    monkeypatch.setattr(lifecycle, "pid_is_running", lambda pid: True)
    monkeypatch.setattr(lifecycle, "read_watch_status", lambda root: _watch("ready"))
    monkeypatch.setattr(lifecycle, "watch_writer_reason", lambda status: None)
    monkeypatch.setattr(lifecycle, "index_maintenance_reason", lambda path, **kwargs: None)


def _workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "index.sqlite").write_bytes(b"")
    return workspace


def _forbid_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail(*_: object, **__: object) -> object:
        raise AssertionError("a healthy, current workspace must not be ensured or indexed")

    monkeypatch.setattr(lifecycle, "_prepare_workspace", _fail)


def test_ready_and_current_workspace_is_never_ensured_or_reindexed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The healthy path pays four cheap probes and no writes."""
    workspace = _workspace(tmp_path)
    _healthy(monkeypatch)
    _forbid_repair(monkeypatch)
    monkeypatch.setattr(lifecycle, "runtime_provenance", lambda: pytest.fail("built diagnostics"))

    assert navigation_repair_reason(workspace) is None
    assert ensure_navigation_ready(workspace) == workspace


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"db_exists": False}, "no-index"),
        ({"state": "uninitialized"}, "not-ready"),
        ({"state": "degraded"}, "not-ready"),
        ({"state": "initializing"}, "not-ready"),
        ({"state": "stopped"}, "not-ready"),
        ({"state": "dead"}, "not-ready"),
        ({"writer_reason": "writer-contract-unknown"}, "stale-writer"),
        ({"writer_reason": "writer-contract-mismatch"}, "stale-writer"),
        ({"missing": ("python",)}, "missing-grammars"),
        ({"stale": True}, "stale-references"),
        ({"handle_reason": "incomplete-handles"}, "incomplete-handles"),
        ({"handle_reason": "handles-unenforced"}, "handles-unenforced"),
        ({"handle_reason": "unreadable-index"}, "unreadable-index"),
    ],
)
def test_every_repair_trigger_is_named(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kwargs: dict[str, object],
    expected: str,
) -> None:
    """Each condition that must force a repair reports its own reason id."""
    workspace = _workspace(tmp_path)
    if kwargs.get("missing"):
        (workspace / "example.py").write_text("x = 1\n")
    _healthy(monkeypatch, **kwargs)  # type: ignore[arg-type]

    assert navigation_repair_reason(workspace) == expected


def test_stale_fingerprint_on_a_ready_daemon_repairs_before_navigating(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The exact regression: READY daemon, migrated schema, stale extraction semantics."""
    workspace = _workspace(tmp_path)
    stale = {"value": True}
    ensured: list[Path] = []

    monkeypatch.setattr(lifecycle, "db_file_path", lambda root: root / "index.sqlite")
    _trusted_writer_and_handles(monkeypatch)
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ())
    monkeypatch.setattr(
        lifecycle,
        "index_maintenance_reason",
        lambda path, **kwargs: "stale-references" if stale["value"] else None,
    )

    def fake_ensure(root: Path, **kwargs: object) -> None:
        ensured.append(root)
        stale["value"] = False

    monkeypatch.setattr(lifecycle, "_prepare_workspace", fake_ensure)

    assert ensure_navigation_ready(workspace) == workspace
    assert ensured == [workspace]
    # Now current: a second navigation call must not rebuild again.
    _forbid_repair(monkeypatch)
    assert ensure_navigation_ready(workspace) == workspace


def test_missing_relevant_grammar_reports_explicit_setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "example.cs").write_text("class Example {}\n")
    _healthy(monkeypatch, missing=("csharp",), indexed_languages=("csharp",))

    with pytest.raises(WorkspaceNotReadyError, match=r"csharp.*synapse grammars install"):
        ensure_navigation_ready(workspace)


def test_irrelevant_missing_grammar_does_not_trigger_repair(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "example.py").write_text("x = 1\n")
    _healthy(monkeypatch, missing=("csharp",))
    _forbid_repair(monkeypatch)

    assert navigation_repair_reason(workspace) is None
    assert ensure_navigation_ready(workspace) == workspace


def test_degraded_workspace_still_initializes_lazily(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lazy initialization of an uninitialized or degraded workspace is unchanged."""
    workspace = _workspace(tmp_path)
    state = {"value": "uninitialized"}
    ensured: list[Path] = []

    monkeypatch.setattr(lifecycle, "db_file_path", lambda root: root / "index.sqlite")
    _trusted_writer_and_handles(monkeypatch)
    monkeypatch.setattr(
        lifecycle,
        "read_metadata",
        lambda root: None if state["value"] == "uninitialized" else SimpleNamespace(languages=()),
    )
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ())

    def fake_ensure(root: Path, **kwargs: object) -> None:
        ensured.append(root)
        state["value"] = "ready"

    monkeypatch.setattr(lifecycle, "_prepare_workspace", fake_ensure)

    assert ensure_navigation_ready(workspace) == workspace
    assert ensured == [workspace]


def test_lost_repair_race_converges_on_the_winners_fresh_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Losing the watch lock is not an error when the winner left a current index."""
    workspace = _workspace(tmp_path)
    stale = {"value": True}

    monkeypatch.setattr(lifecycle, "db_file_path", lambda root: root / "index.sqlite")
    _trusted_writer_and_handles(monkeypatch)
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ())
    monkeypatch.setattr(
        lifecycle,
        "index_maintenance_reason",
        lambda path, **kwargs: "stale-references" if stale["value"] else None,
    )

    def losing_ensure(root: Path, **kwargs: object) -> None:
        # The concurrent winner finishes its atomic rebuild while we are blocked.
        stale["value"] = False
        raise WatchAlreadyRunning(f"watch daemon already running for {root} (pid 1)")

    monkeypatch.setattr(lifecycle, "_prepare_workspace", losing_ensure)

    assert ensure_navigation_ready(workspace) == workspace


def test_lost_repair_race_with_a_still_stale_index_fails_by_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A race that leaves the index stale must not be presented as a working workspace."""
    workspace = _workspace(tmp_path)
    _healthy(monkeypatch, stale=True)
    # The wait is bounded; shorten it so the failure path stays a fast test.
    monkeypatch.setattr(lifecycle, "NAVIGATION_REPAIR_TIMEOUT_S", 0.05)
    monkeypatch.setattr(lifecycle, "_NAVIGATION_POLL_INTERVAL_S", 0.01)

    def losing_ensure(root: Path, **kwargs: object) -> None:
        raise WatchAlreadyRunning(f"watch daemon already running for {root} (pid 1)")

    monkeypatch.setattr(lifecycle, "_prepare_workspace", losing_ensure)

    with pytest.raises(WorkspaceNotReadyError, match="did not finish"):
        ensure_navigation_ready(workspace)


def test_locked_reader_does_not_wait_for_a_competing_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.core.index import schema

    root = _workspace(tmp_path)
    index_workspace(root)
    db = db_file_path(root)
    SymbolIndex(db).set_meta(REFERENCE_FINGERPRINT_KEY, "stale")
    ticks = count(step=6)
    monkeypatch.setattr(schema, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(lifecycle, "sleep", lambda _: pytest.fail("no competing writer"))
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
        assert reader.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        with pytest.raises(WorkspaceNotReadyError, match="locked"):
            ensure_navigation_ready(root)
        assert reader.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert SymbolIndex(db).get_meta(REFERENCE_FINGERPRINT_KEY) == "stale"
    assert not list(db.parent.glob(".index.*.tmp*"))


@pytest.mark.parametrize("handoff", [False, True])
def test_abandoned_repair_stops_waiting_after_the_owner_leaves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, handoff: bool
) -> None:
    root = _workspace(tmp_path)
    _healthy(monkeypatch, state="stopped")
    lock = WatchLock.for_handoff(root) if handoff else WatchLock(root)
    ticks = count()
    polls = 0

    def poll(_: float) -> None:
        nonlocal polls
        polls += 1
        if polls == 4:
            lock.release()

    monkeypatch.setattr(lifecycle, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(lifecycle, "sleep", poll)
    with lock:
        assert not lifecycle._await_concurrent_repair(root)
    assert 4 <= polls < 10


def test_repair_that_does_not_restore_freshness_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A repair is only believed when the workspace is actually queryable afterwards."""
    workspace = _workspace(tmp_path)
    _healthy(monkeypatch, stale=True)
    monkeypatch.setattr(lifecycle, "_prepare_workspace", lambda root, **kwargs: None)

    with pytest.raises(WorkspaceNotReadyError, match="still stale-references"):
        ensure_navigation_ready(workspace)


def test_readiness_probe_never_creates_workspace_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The probe runs while a daemon may own the database, so it must not write."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    data_root = tmp_path / "probe-data"
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(data_root))

    assert navigation_repair_reason(workspace) == "no-index"
    assert not data_root.exists()


def test_concurrent_repair_wait_is_bounded_and_polls_until_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lost race waits for the winner rather than failing on a lock it never caused."""
    workspace = _workspace(tmp_path)
    remaining = {"polls": 3}

    monkeypatch.setattr(lifecycle, "db_file_path", lambda root: root / "index.sqlite")
    _trusted_writer_and_handles(monkeypatch)
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ())
    monkeypatch.setattr(lifecycle, "NAVIGATION_REPAIR_TIMEOUT_S", 5.0)
    monkeypatch.setattr(lifecycle, "_NAVIGATION_POLL_INTERVAL_S", 0.01)

    def status(root: Path) -> SimpleNamespace:
        # The winner has stopped the daemon to take the watch lock, so the workspace
        # reads as not-ready until its atomic swap lands.
        if remaining["polls"] > 0:
            remaining["polls"] -= 1
            return _watch("stopped")
        return _watch("ready")

    monkeypatch.setattr(lifecycle, "read_watch_status", status)

    def losing_ensure(root: Path, **kwargs: object) -> None:
        raise WatchAlreadyRunning(f"watch daemon already running for {root} (pid 1)")

    monkeypatch.setattr(lifecycle, "_prepare_workspace", losing_ensure)

    assert ensure_navigation_ready(workspace) == workspace
    assert remaining["polls"] == 0


def test_cold_navigation_indexes_python_without_installing_other_grammars(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if "python" not in downloaded_languages():
        pytest.skip("Python grammar is required for this integration test")
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "example.py").write_text("def offline_example():\n    return 42\n")
    (workspace / "ignored.cs").write_text("class Ignored {}\n")
    (workspace / ".synapseignore").write_text("ignored.cs\n")
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ("csharp",))

    def no_install() -> tuple[str, ...]:
        raise AssertionError("navigation must not download grammars")

    monkeypatch.setattr(lifecycle, "install_grammars", no_install)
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
        lambda root: _watch("ready" if db_file_path(root).exists() else "stopped"),
    )
    monkeypatch.setattr(lifecycle, "pid_is_running", lambda pid: True)

    oriented = json.loads(synapse_orient(["offline_example"], workspace_path=str(workspace)))
    match = next(item for item in oriented["matches"] if item["n"] == "offline_example")
    inspected = json.loads(synapse_inspect([match["h"]], workspace_path=str(workspace)))
    assert inspected["symbols"][0]["n"] == "offline_example"

    # Warm reads see the last indexed snapshot. A failed watcher sweep triggers
    # a fresh check of the source tree on the next navigation request.
    (workspace / "added.cs").write_text("class Added {}\n")
    assert navigation_repair_reason(workspace) is None
    monkeypatch.setattr(lifecycle, "pid_is_running", lambda pid: False)
    with pytest.raises(WorkspaceNotReadyError, match=r"csharp.*synapse grammars install"):
        synapse_orient(["Added"], workspace_path=str(workspace))


def test_cold_navigation_with_missing_python_reports_setup_without_downloading(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "example.py").write_text("value = 42\n")
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ("python",))

    def no_install() -> tuple[str, ...]:
        raise AssertionError("navigation must not download grammars")

    monkeypatch.setattr(lifecycle, "install_grammars", no_install)
    with pytest.raises(WorkspaceNotReadyError, match=r"python.*synapse grammars install"):
        synapse_orient(["value"], workspace_path=str(workspace))


def test_ready_navigation_uses_only_two_read_snapshots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if "python" not in downloaded_languages():
        pytest.skip("Python grammar is required for this integration test")
    root = _workspace(tmp_path)
    (root / "app.py").write_text("def entrypoint(): pass\n")
    index_workspace(root)
    monkeypatch.setattr(lifecycle, "pid_is_running", lambda pid: True)
    monkeypatch.setattr(lifecycle, "read_watch_status", lambda root: _watch("ready"))
    monkeypatch.setattr(lifecycle, "watch_writer_reason", lambda status: None)
    monkeypatch.setattr(lifecycle, "missing_grammars", lambda: ())
    original = sqlite3.connect
    opened: list[str] = []
    connections: list[sqlite3.Connection] = []
    queries: list[str] = []

    def trace(database: str, **kwargs: Any) -> sqlite3.Connection:
        opened.append(database)
        conn: sqlite3.Connection = original(database, **kwargs)
        connections.append(conn)
        conn.set_trace_callback(queries.append)
        return conn

    monkeypatch.setattr(sqlite3, "connect", trace)
    result = json.loads(synapse_orient(["entrypoint"], workspace_path=str(root)))
    handle = next(m["h"] for m in result["matches"] if m["n"] == "entrypoint")
    assert len(opened) == 2
    assert "def entrypoint()" in synapse_inspect([handle], workspace_path=str(root))
    assert len(opened) == 4 and all("mode=ro" in uri for uri in opened)
    for connection in connections:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            connection.execute("SELECT 1")
    assert not any(q.lstrip().upper().startswith("CREATE") for q in queries)

    with closing(original(db_file_path(root))) as conn:
        conn.execute("DELETE FROM index_meta WHERE key=?", (REFERENCE_FINGERPRINT_KEY,))
        conn.commit()
    assert navigation_repair_reason(root) == "stale-references"


def test_read_only_snapshot_reopens_after_replacement(tmp_path: Path) -> None:
    path = tmp_path / "sub #dir" / "index.sqlite"
    index = SymbolIndex(path, read_only=True)
    with pytest.raises(sqlite3.OperationalError), index.read_session():
        pass
    assert not path.parent.exists()
    for name in ("first", "replacement"):
        replacement = tmp_path / "new.sqlite"
        with closing(sqlite3.connect(replacement)) as conn:
            conn.execute(f"CREATE TABLE {name}(id INTEGER)")
        path.parent.mkdir(exist_ok=True)
        replacement.replace(path)
        with index.read_session() as reads:
            assert reads.connection.execute("SELECT name FROM sqlite_master").fetchone()[0] == name
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                reads.connection.execute(f"DELETE FROM {name}")
