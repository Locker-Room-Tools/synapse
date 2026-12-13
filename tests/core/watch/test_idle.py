"""Automatic watcher expiry and synchronous workspace wake-up."""

import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from tree_sitter_language_pack import downloaded_languages

from synapse.core import lifecycle, workspace
from synapse.core.indexing import index_workspace
from synapse.core.lifecycle import WorkspaceState, workspace_status_payload
from synapse.core.watch import (
    ensure_watch_daemon,
    read_watch_status,
    supervisor,
    wait_for_watch_to_stop,
)
from synapse.core.watch.reconcile import PollingSweep
from synapse.core.watch.state import pid_is_running
from synapse.core.workspace import (
    data_dir_path,
    record_workspace_use,
    watch_idle_timeout_s,
    watch_lock_path,
)
from synapse.mcp.tools import synapse_orient, synapse_search_symbols


@pytest.mark.parametrize(
    ("hours", "seconds"), [("0", 0), ("0.5", 1800), ("nan", 86400), ("-1", 86400), ("oops", 86400)]
)
def test_watch_idle_timeout(monkeypatch: pytest.MonkeyPatch, hours: str, seconds: int) -> None:
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", hours)
    assert watch_idle_timeout_s() == seconds


@pytest.mark.parametrize(("automatic", "hours"), [(False, "1"), (True, "0"), (True, "0.5")])
def test_manual_opted_out_and_active_watches_keep_polling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, automatic: bool, hours: str
) -> None:
    monkeypatch.setenv(supervisor.AUTO_WATCH_ENV, "1" if automatic else "0")
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", hours)
    stop = threading.Event()
    marker = data_dir_path(tmp_path) / "last-used"
    marker.parent.mkdir(parents=True)
    marker.touch()
    os.utime(marker, (1, 1))
    sweeps = 0

    def reconcile(_sweep: object, root: Path) -> None:
        nonlocal sweeps
        sweeps += 1
        if hours == "0.5":
            record_workspace_use(root)
        if sweeps == 2:
            stop.set()

    monkeypatch.setattr(PollingSweep, "poll", reconcile)
    monkeypatch.setattr(stop, "wait", lambda timeout: True)
    supervisor.run_watch_foreground(tmp_path, stop_event=stop)
    assert sweeps == 2
    assert (marker.stat().st_mtime > 1) == (hours == "0.5")


def test_failed_wake_cannot_publish_readiness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    index_workspace(root)

    def fail_sweep(_sweep: object, path: Path) -> None:
        assert workspace_status_payload(path)["state"] == WorkspaceState.INITIALIZING
        raise OSError("sweep failed")

    monkeypatch.setattr(PollingSweep, "poll", fail_sweep)
    with pytest.raises(OSError, match="sweep failed"):
        supervisor.run_watch_foreground(root, once=True)
    assert read_watch_status(root).needs_reconcile
    assert not watch_lock_path(root).exists()


@pytest.mark.parametrize("request_kind", ["navigation", "full", "startup"])
def test_idle_daemon_releases_lock_and_first_request_sees_offline_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request_kind: str
) -> None:
    if "python" not in downloaded_languages():
        pytest.skip("Python grammar is required for this integration test")
    root = tmp_path / "workspace"
    root.mkdir()
    source = root / "example.py"
    source.write_text("def previous(): pass\n")
    monkeypatch.delenv("SYNAPSE_WATCH_IDLE_HOURS", raising=False)
    index_workspace(root)
    marker = data_dir_path(root) / "last-used"
    try:
        initial = ensure_watch_daemon(root, poll_interval_s=1)
        assert initial.last_reconcile_finished_at
        os.utime(marker, (1, 1))
        assert wait_for_watch_to_stop(root, timeout_s=10)
        deadline = time.monotonic() + 5
        while pid_is_running(initial.pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not pid_is_running(initial.pid)
        assert read_watch_status(root).needs_reconcile
        assert marker.stat().st_mtime == 1
        assert not watch_lock_path(root).exists()
        source.write_text("def current(): pass\n")
        if request_kind == "startup":
            assert ensure_watch_daemon(root).last_reconcile_finished_at
        if request_kind == "full":
            assert synapse_search_symbols("current", workspace_path=str(root))["items"]
        else:
            result = json.loads(synapse_orient(["current", "previous"], workspace_path=str(root)))
            assert [item["n"] for item in result["matches"]] == ["current"]
            assert "previous" in result["unmatched_terms"]
        assert marker.stat().st_mtime > 1
        assert workspace_status_payload(root)["state"] == WorkspaceState.READY
    finally:
        supervisor.request_watch_stop(root)
        assert wait_for_watch_to_stop(root, timeout_s=10)


@pytest.mark.parametrize("automatic", [True, False])
def test_installation_change_retires_only_automatic_watch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, automatic: bool
) -> None:
    monkeypatch.setenv(supervisor.AUTO_WATCH_ENV, "1" if automatic else "0")
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "0")
    monkeypatch.setattr(supervisor, "installation_changed", lambda: True)
    stop = threading.Event()
    calls = 0

    def poll(_sweep: object, _root: Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            stop.set()

    monkeypatch.setattr(PollingSweep, "poll", poll)
    monkeypatch.setattr(stop, "wait", lambda timeout: True)
    status = supervisor.run_watch_foreground(tmp_path, stop_event=stop)
    assert calls == (1 if automatic else 2)
    assert not status.running and not watch_lock_path(tmp_path).exists()
    assert read_watch_status(tmp_path).needs_reconcile is automatic


@pytest.mark.parametrize(
    ("backend_name", "override", "automatic", "expected"),
    [
        ("events", None, True, [0, 5, 15, 35, 65, 68, 73]),
        ("polling", None, True, [0, 5, 10, 15, 20, 25, 30]),
        ("events", 2, True, [0, 2, 4, 6, 8, 10, 12]),
        ("events", None, False, [0, 5, 10, 15, 20, 25, 30]),
    ],
)
def test_only_idle_automatic_events_extend_safety_sweeps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend_name: str,
    override: int | None,
    automatic: bool,
    expected: list[int],
) -> None:
    monkeypatch.setenv(supervisor.AUTO_WATCH_ENV, "1" if automatic else "0")
    stop = threading.Event()
    now = 0.0
    scans: list[float] = []

    def poll(sweep: PollingSweep, root: Path) -> bool:
        scans.append(now)
        if len(scans) == len(expected):
            stop.set()
        return now == 68

    def wait(event: threading.Event, timeout: float) -> bool:
        nonlocal now
        if now < 68 <= now + timeout:
            now = 68
            return True
        now += timeout
        return event.is_set()

    backend = SimpleNamespace(name=backend_name, start=lambda: None, stop=lambda: None, wait=wait)
    monkeypatch.setattr(supervisor, "watch_backend", lambda *args, **kwargs: backend)
    monkeypatch.setattr(supervisor, "time", SimpleNamespace(monotonic=lambda: now, time=time.time))
    monkeypatch.setattr(PollingSweep, "poll", poll)
    supervisor.run_watch_foreground(tmp_path, poll_interval_s=override, stop_event=stop)
    assert scans == pytest.approx(expected)


def test_backoff_respects_hash_interval_and_recovers_after_event_loss() -> None:
    assert supervisor._sweep_delay(5, 20, quiet=True, adaptive=True, full_interval=13) == 13
    assert supervisor._sweep_delay(5, 20, quiet=False, adaptive=True, full_interval=600) == 5
    assert supervisor._sweep_delay(5, 20, quiet=True, adaptive=False, full_interval=600) == 5


def test_native_use_coalesces_without_signalling_during_active_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "24")
    marker = data_dir_path(tmp_path) / "last-used"
    marker.parent.mkdir(parents=True)
    marker.touch()
    os.utime(marker, (1, 1))
    assert record_workspace_use(tmp_path) is not None
    touched = marker.stat().st_mtime_ns
    assert record_workspace_use(tmp_path) is None
    assert marker.stat().st_mtime_ns == touched
    recent = time.time() - 10
    os.utime(marker, (recent, recent))
    assert record_workspace_use(tmp_path) is None
    assert marker.stat().st_mtime > recent
    monkeypatch.delenv("SYNAPSE_WATCH_EVENTS")
    os.utime(marker, (1, 1))
    assert record_workspace_use(tmp_path) is None


def test_native_resume_finds_an_edit_without_a_file_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    monkeypatch.setenv(supervisor.AUTO_WATCH_ENV, "1")
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "24")
    index_workspace(root)
    stamp = time.time() - 60
    os.utime(data_dir_path(root) / "last-used", (stamp, stamp))
    waiting, stop = threading.Event(), threading.Event()

    def silent(event: threading.Event, timeout: float) -> bool:
        waiting.set()
        return event.wait(min(timeout, 0.01))

    backend = SimpleNamespace(name="events", start=lambda: None, stop=lambda: None, wait=silent)
    monkeypatch.setattr(supervisor, "watch_backend", lambda *args, **kwargs: backend)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(supervisor.run_watch_foreground, root, stop_event=stop)
        try:
            assert waiting.wait(5)
            (root / "added.py").write_text("def resumed_marker(): pass\n")
            result = json.loads(synapse_orient(["resumed_marker"], workspace_path=str(root)))
            assert result["matches"][0]["n"] == "resumed_marker"
        finally:
            stop.set()
            future.result(timeout=5)


def test_resume_verifies_membership_and_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "monotonic", lambda: 1.0)
    root = tmp_path / "workspace"
    root.mkdir()
    source = root / "main.py"
    source.write_text("answer = 1\n")
    assert not lifecycle._small_workspace_unchanged(root)
    index_workspace(root)
    assert lifecycle._small_workspace_unchanged(root)
    extra = root / "new.py"
    extra.touch()
    assert not lifecycle._small_workspace_unchanged(root)
    extra.unlink()
    stamp = source.stat().st_mtime_ns
    source.write_text("answer = 2\n")
    os.utime(source, ns=(stamp, stamp))
    assert not lifecycle._small_workspace_unchanged(root)
    source.unlink()
    assert not lifecycle._small_workspace_unchanged(root)


@pytest.mark.parametrize("reason", ["bytes", "files", "entries", "deadline"])
def test_resume_falls_back_when_verification_exceeds_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    if reason == "bytes":
        (root / "long.py").write_text("#" * ((1 << 20) + 1))
    elif reason == "files":
        for i in range(65):
            (root / f"code{i}.py").touch()
    elif reason == "entries":
        for i in range(513):
            (root / f"other{i}.unknown").touch()
    index_workspace(root)
    clock = iter((1.0, 1.1))
    monkeypatch.setattr(
        lifecycle, "monotonic", lambda: next(clock) if reason == "deadline" else 1.0
    )
    assert not lifecycle._small_workspace_unchanged(root)


def test_resume_wait_is_shared_only_within_one_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    root = tmp_path / "workspace"
    root.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    marker = data_dir_path(root) / "last-used"
    marker.parent.mkdir(parents=True)
    marker.touch()
    os.utime(marker, (1, 1))
    entered, release, joined = threading.Event(), threading.Event(), threading.Event()

    def wait(path: Path, resumed: float) -> None:
        assert path == root
        assert not entered.is_set()
        entered.set()
        assert release.wait(5)

    def follow() -> None:
        joined.set()
        lifecycle._record_navigation(root)

    monkeypatch.setattr(lifecycle, "_wait_for_resume", wait)
    with ThreadPoolExecutor(3) as pool:
        first = pool.submit(lifecycle._record_navigation, root)
        try:
            assert entered.wait(5)
            second = pool.submit(follow)
            assert joined.wait(5)
            pool.submit(lifecycle._record_navigation, other).result(timeout=2)
            assert not second.done()
        finally:
            release.set()
        first.result(timeout=2)
        second.result(timeout=2)


def test_native_resume_skips_wait_for_verified_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "main.py").write_text("answer = 1\n")
    index_workspace(root)
    status = SimpleNamespace(
        running=True,
        degraded=False,
        needs_reconcile=False,
        backend="events",
        last_reconcile_started_at=None,
    )
    monkeypatch.setattr(lifecycle, "read_watch_status", lambda _: status)
    monkeypatch.setattr(lifecycle, "watch_writer_reason", lambda _: None)
    monkeypatch.setattr(lifecycle, "monotonic", lambda: 1.0)
    monkeypatch.setattr(lifecycle, "sleep", lambda _: pytest.fail("waited for unchanged files"))
    lifecycle._wait_for_resume(root, time.time())


def test_native_request_rechecks_age_on_the_same_marker_after_locking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    marker = data_dir_path(tmp_path) / "last-used"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    os.utime(marker, (1, 1))
    resolutions = 0

    def resolve(root: Path) -> Path:
        nonlocal resolutions
        resolutions += 1
        return data_dir_path(root)

    def simulate_other_client(fd: int) -> None:
        os.utime(marker, None)

    monkeypatch.setattr(workspace, "data_dir_path", resolve)
    monkeypatch.setattr(workspace, "_lock_resume_marker", simulate_other_client)
    with workspace.record_navigation_use(tmp_path) as resumed:
        assert resumed is None
    assert resolutions == 1


def test_navigation_waits_for_another_process_consuming_the_idle_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    marker = data_dir_path(tmp_path) / "last-used"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    os.utime(marker, (1, 1))
    script = """
import sys
from pathlib import Path
from synapse.core.workspace import record_navigation_use
root = Path(sys.argv[1])
with record_navigation_use(root) as resumed:
    assert resumed is not None
    print('waiting', flush=True)
    sys.stdin.readline()
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            assert child.stdout and child.stdout.readline().strip() == "waiting"
            blocked = False

            def release(delay: float) -> None:
                nonlocal blocked
                blocked = True
                child.communicate(input="done\n", timeout=5)

            monkeypatch.setattr(
                workspace,
                "time",
                SimpleNamespace(monotonic=time.monotonic, time=time.time, sleep=release),
            )
            lifecycle._record_navigation(tmp_path)
            assert blocked and child.returncode == 0
        finally:
            if child.poll() is None:
                child.kill()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX advisory locks")
def test_resume_marker_lock_contention_has_a_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl

    marker = data_dir_path(tmp_path) / "last-used"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    times = iter((1.0, 1.31))
    clock = SimpleNamespace(monotonic=lambda: next(times), time=time.time)
    monkeypatch.setattr(workspace, "time", clock)
    with marker.open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with workspace.record_navigation_use(tmp_path):
            assert next(times, None) is None
