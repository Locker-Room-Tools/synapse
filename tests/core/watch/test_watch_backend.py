"""Tests for the watch backend seam."""

import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.watch import backend as watch_module
from synapse.core.watch import run_watch_foreground
from synapse.core.watch.backend import PollingWatchBackend, RawEvent, RawEventKind
from synapse.core.workspace import db_file_path


def test_polling_backend_satisfies_watch_backend_contract(tmp_path: Path) -> None:
    """The polling backend exposes the WatchBackend surface and is a safe no-op."""
    backend = PollingWatchBackend(tmp_path)

    assert backend.name == "polling"
    assert backend.degraded is False
    assert backend.root == tmp_path
    backend.start()
    backend.start()
    backend.stop()
    backend.stop()


def test_raw_event_defaults_and_kinds() -> None:
    """Raw events carry an optional rename source and cover all backend kinds."""
    event = RawEvent(path=Path("a.py"), kind=RawEventKind.CREATED, timestamp=1.0)
    assert event.old_path is None

    renamed = RawEvent(
        path=Path("b.py"),
        kind=RawEventKind.RENAMED,
        timestamp=2.0,
        old_path=Path("a.py"),
    )
    assert renamed.old_path == Path("a.py")
    assert {kind.value for kind in RawEventKind} == {
        "created",
        "modified",
        "deleted",
        "renamed",
        "overflow",
    }


def test_native_wakes_fall_back_on_stream_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stream(root: Path, **options: object) -> Iterator[set[tuple[int, str]]]:
        assert root == tmp_path
        assert options["yield_on_timeout"]
        yield set()
        yield set()
        yield {(1, str(root / "hint.py"))}
        raise OSError("overflow")

    monkeypatch.setattr(watch_module, "import_module", lambda name: SimpleNamespace(watch=stream))
    wake = watch_module.watch_backend(tmp_path, events=True)
    # The test store is normally under tmp_path, so select a separate store.
    assert type(wake) is PollingWatchBackend
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path.parent / "elsewhere"))
    wake = watch_module.watch_backend(tmp_path, events=True)
    wake.start()
    assert wake.name == "events"
    stop = threading.Event()
    assert not wake.wait(stop, 0.2)
    assert wake.wait(stop, 0.2)
    assert wake.wait(stop, 0.2)
    assert wake.name == "polling"
    assert not wake.wait(stop, 0)
    stop.set()
    assert wake.wait(stop, 1)
    wake.stop()


def test_native_events_are_optional(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(name: str) -> None:
        raise ImportError(name)

    monkeypatch.setattr(watch_module, "import_module", missing)
    assert type(watch_module.watch_backend(tmp_path, events=False)) is PollingWatchBackend
    wake = watch_module.EventWatchBackend(tmp_path)
    wake.start()
    assert wake.name == "polling"
    wake.stop()


def test_only_hints_below_ignored_directories_are_skipped(tmp_path: Path) -> None:
    config = tmp_path / ".synapseignore"
    config.write_text("output/\n")
    ignored = {(1, str(tmp_path / "output/nested/generated.py"))}
    assert not watch_module._needs_sweep(tmp_path, ignored)
    for path in (
        "src/kept.py",
        "output",
        ".git/HEAD",
        ".synapse/config.json",
        ".synapseignore",
        "output/pyvenv.cfg",
        "output/../kept.py",
        "../outside.py",
    ):
        assert watch_module._needs_sweep(tmp_path, ignored | {(2, str(tmp_path / path))})
    assert watch_module._needs_sweep(
        tmp_path, {(1, str(tmp_path / f"output/{i}")) for i in range(257)}
    )
    config.write_text("")
    assert watch_module._needs_sweep(tmp_path, ignored)


def test_silent_event_loss_still_reconciles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / ".synapseignore").write_text("output/\n")
    target = root / "probe.py"
    target.write_text("def first(): pass\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    stop = threading.Event()

    slots = threading.BoundedSemaphore()
    acquire = slots.acquire
    queued = False

    def busy_once(*, timeout: float) -> bool:
        nonlocal queued
        if not queued:
            queued = True
            return False
        return acquire(timeout=timeout)

    def silent(*args: object, **kwargs: object) -> Iterator[set[tuple[int, str]]]:
        yield set()
        monkeypatch.setattr(slots, "acquire", busy_once)
        target.write_text("def second(): pass\n")
        assert not index.search_symbols("second")
        for _ in range(20):
            if index.search_symbols("second"):
                stop.set()
                return
            time.sleep(0.1)
            yield {(1, str(root / "output/generated.py"))}
        stop.set()

    monkeypatch.setattr(watch_module, "import_module", lambda name: SimpleNamespace(watch=silent))
    status = run_watch_foreground(
        root, events=True, poll_interval_s=1, stop_event=stop, work_slots=slots
    )
    assert queued and status.backend == "events"
    assert index.search_symbols("second") and not index.search_symbols("first")
