"""Process-level probes for the private shared watcher."""

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from research.engine.shared_watch import WatchHost
from research.engine.worktree_seed import verify
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.watch import read_watch_status
from synapse.core.watch.state import append_journal_intent, read_unfinished_journal
from synapse.core.workspace import data_dir_path, db_path, watch_lock_path


@pytest.fixture
def pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[WatchHost, Path, Path]]:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "24")
    first, second = tmp_path / "trees/a", tmp_path / "trees/b"
    for root in (first, second):
        root.mkdir(parents=True)
        (root / "lib.py").write_text("def previous(): pass\n")
        index_workspace(root, force=True)
    host = WatchHost(tmp_path, limit=1)
    try:
        yield host, first, second
    finally:
        host.close()


def test_independent_stop_and_idle_wake(pair: tuple[WatchHost, Path, Path]) -> None:
    host, a, b = pair
    one, two = host.start(a), host.start(b)
    host.wait(a, one)
    host.wait(b, two)
    assert host.start(a) == one
    assert not host.stop(b, one)
    assert host.stop(a, one)
    host.wait(a, one, "stopped")
    assert not watch_lock_path(a).exists()
    assert watch_lock_path(b).exists()
    assert read_watch_status(b).pid == host.process.pid
    replacement = host.start(a)
    host.wait(a, replacement)
    assert replacement != one and not host.stop(a, one)
    os.utime(data_dir_path(a) / "last-used", (1, 1))
    host.wait(a, replacement, "stopped", timeout=10)
    assert read_watch_status(a).needs_reconcile
    (a / "lib.py").write_text("def offline(): pass\n")
    fresh = host.start(a)
    host.wait(a, fresh)
    assert SymbolIndex(db_path(a)).search_symbols("offline")
    assert host.start(b) == two
    host.wait(b, two)
    assert SymbolIndex(db_path(b)).search_symbols("previous")


@pytest.mark.skipif(os.name != "posix", reason="Uses a dangling symlink")
def test_failed_sweep_does_not_stop_sibling(pair: tuple[WatchHost, Path, Path]) -> None:
    host, a, b = pair
    first, second = host.start(a), host.start(b)
    host.wait(a, first)
    host.wait(b, second)
    (a / "broken.py").symlink_to("missing.py")
    (b / "lib.py").write_text("def survived(): pass\n")
    host.wait(a, first, "failed", timeout=10)
    assert not watch_lock_path(a).exists()
    assert read_watch_status(a).errors_count == 1
    (a / "broken.py").unlink()
    host.wait(a, host.start(a))
    assert host.start(b) == second
    deadline = time.monotonic() + 10
    while not SymbolIndex(db_path(b)).search_symbols("survived"):
        assert time.monotonic() < deadline
        time.sleep(0.1)
    assert host.stop(b, second)
    host.wait(b, second, "stopped")
    assert SymbolIndex(db_path(b)).search_symbols("survived")


def test_crash_reopens_only_requested_roots(pair: tuple[WatchHost, Path, Path]) -> None:
    host, a, b = pair
    first, second = host.start(a), host.start(b)
    host.wait(a, first)
    host.wait(b, second)
    old = host.process.pid
    host.process.kill()
    host.process.join(10)
    assert not host.process.is_alive()
    assert not host.stop(a, first)
    assert watch_lock_path(a).exists()
    (a / "lib.py").write_text("def recovered(): pass\n")
    append_journal_intent(a, batch_id="lost", reindex_paths=["lib.py"], remove_paths=[])
    new = host.start(a)
    host.wait(a, new)
    assert host.process.pid != old
    assert not host.stop(a, first)
    assert read_watch_status(b).pid == old
    assert not read_unfinished_journal(a)
    assert SymbolIndex(db_path(a)).search_symbols("recovered")
    assert host.stop(a, new)
    host.wait(a, new, "stopped")
    recovered = verify(a)
    index_workspace(a, force=True)
    assert verify(a) == recovered
    host.wait(b, host.start(b))
    assert not host.stop(b, second)


def test_upgrade_drains_old_watchers_and_rejects_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.core.provenance import DISTRIBUTION_NAME

    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "0")
    site = tmp_path / "site"
    site.mkdir()
    monkeypatch.syspath_prepend(str(site))
    root = tmp_path / "trees/a"
    root.mkdir(parents=True)
    (root / "lib.py").write_text("def previous(): pass\n")
    index_workspace(root, force=True)
    host = WatchHost(tmp_path)
    try:
        token = host.start(root)
        host.wait(root, token)
        dist = site / (DISTRIBUTION_NAME.replace("-", "_") + "-999.0.0.dist-info")
        dist.mkdir()
        (dist / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {DISTRIBUTION_NAME}\nVersion: 999.0.0\n"
        )
        host.wait(root, token, "stopped", timeout=10)
        assert not watch_lock_path(root).exists()
        assert read_watch_status(root).needs_reconcile
        with pytest.raises(RuntimeError, match="Restart the controller"):
            host.start(root)
    finally:
        host.close()
