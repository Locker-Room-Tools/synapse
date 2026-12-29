"""Integration checks with real, isolated automatic watch processes."""

import errno
import json
import os
import signal
import socket
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace, references
from synapse.core.lifecycle import ensure_navigation_ready
from synapse.core.trust import SESSION_GRANT, set_workspace_trust
from synapse.core.watch import shared, supervisor
from synapse.core.watch.daemon import (
    WatchDaemonError,
    ensure_watch_daemon,
    wait_for_watch_to_stop,
    watch_is_running,
)
from synapse.core.watch.state import pid_is_running, read_watch_status, watch_status_payload
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_dir_path, db_file_path, workspaces_dir

pytestmark = pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="Unix watch host")


def _wait_for_exit(pid: int) -> None:
    deadline = time.monotonic() + 5
    while pid_is_running(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not pid_is_running(pid)


@pytest.fixture
def roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, Path]]:
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "24")
    pair = tmp_path / "left", tmp_path / "right"
    for root in pair:
        root.mkdir()
        (root / "worker.py").write_text("def before(): pass\n")
        index_workspace(root)
    try:
        yield pair
    finally:
        for root in pair:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


def test_definition_control_checks_session_and_grant(
    roots: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = roots[0].resolve()
    monkeypatch.delenv(SESSION_GRANT, raising=False)
    monkeypatch.delenv("SYNAPSE_CSHARP_PROJECT", raising=False)
    session = shared._Session("live", threading.Event(), threading.current_thread())
    slots = threading.Semaphore()
    request: dict[str, object] = dict(
        v=1,
        op="definition",
        root=str(root),
        session="live",
        environment=shared._environment(),
        caller="missing",
        line=1,
        column=1,
    )
    client, peer = socket.socketpair()
    with client, peer:

        def dispatch(**changes: object) -> dict[str, object] | None:
            return shared._dispatch(peer, request | changes, {root: session}, slots, slots)

        assert dispatch() == {}
        set_workspace_trust(root, revoke=False)
        assert dispatch(session="expired") == {}
        assert dispatch(environment="other") == {}
        assert dispatch(column=True) == {}
        with session.lookup:
            assert dispatch() == {"busy": True}
        assert dispatch() is None
        result = shared._receive(client)
        assert json.loads(str(result["result"]))["definition_rejected"] == "unknown-caller"
        monkeypatch.setenv(SESSION_GRANT, str(root))
        assert dispatch() == {}
        monkeypatch.delenv(SESSION_GRANT)
        set_workspace_trust(root, revoke=True)
        assert dispatch() == {}


@pytest.mark.slow
def test_election_sleep_wake_and_stale_stop(
    roots: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    left, right = roots
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(lambda r: ensure_watch_daemon(r, poll_interval_s=1), roots * 4))
    first = statuses[0]
    assert first.pid and first.shared_session and first.backend == "shared-polling"
    assert {s.pid for s in statuses} == {first.pid}
    assert len({s.shared_session for s in statuses}) == 2
    assert "shared_session" not in watch_status_payload(left)
    with monkeypatch.context() as legacy:
        legacy.setenv("SYNAPSE_SHARED_WATCH", "0")
        assert workspaces_dir().name == "workspaces"
        assert not db_file_path(left).exists()
        assert not request_watch_stop(left).running
    assert watch_is_running(left)

    marker = data_dir_path(left) / "last-used"
    os.utime(marker, (1, 1))
    assert wait_for_watch_to_stop(left)
    assert read_watch_status(left).needs_reconcile
    (left / "worker.py").write_text("def after_wake(): pass\n")
    marker.touch()
    fresh = ensure_watch_daemon(left, poll_interval_s=1)
    assert fresh.pid == first.pid and fresh.shared_session != first.shared_session
    assert not fresh.needs_reconcile
    assert SymbolIndex(db_file_path(left)).search_symbols("after_wake")
    with pytest.raises(WatchDaemonError, match="rejected"):
        shared.stop_shared_watch(left, first)
    request_watch_stop(left, expected_pid=first.pid, expected_session=first.shared_session)
    assert watch_is_running(left)
    request_watch_stop(left)
    assert wait_for_watch_to_stop(left)
    assert watch_is_running(right)
    os.utime(data_dir_path(right) / "last-used", (1, 1))
    assert wait_for_watch_to_stop(right)
    _wait_for_exit(first.pid)
    assert not (shared._directory() / "control").exists()


@pytest.mark.slow
def test_host_crash_and_disconnected_clients(roots: tuple[Path, Path]) -> None:
    left, right = roots
    original = ensure_watch_daemon(left)
    assert original.pid and original.shared_session
    assert ensure_watch_daemon(right).pid == original.pid
    address = shared._directory() / "control"
    assert address.stat().st_mode & 0o777 == 0o600
    for message in (b"{", b"[]\n", b"a" * 8193, b"{}\n"):
        with socket.socket(socket.AF_UNIX) as peer:
            peer.connect(str(address))
            # A rejected oversized frame may close before the final byte is sent.
            try:
                peer.sendall(message)
            except OSError as exc:
                assert len(message) > shared._LIMIT
                assert exc.errno in {errno.EPIPE, errno.ECONNRESET, errno.ENOTCONN}
    with pytest.raises(WatchDaemonError, match="rejected"):
        shared.stop_shared_watch(right, original)
    with pytest.raises(WatchDaemonError, match="Missing"):
        shared.stop_shared_watch(left, replace(original, shared_session=None))
    assert watch_is_running(left) and watch_is_running(right)
    os.kill(original.pid, signal.SIGKILL)
    _wait_for_exit(original.pid)
    assert address.is_socket()
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(ensure_watch_daemon, roots)
    assert a.pid == b.pid != original.pid
    assert a.shared_session != original.shared_session
    assert a.pid
    os.kill(a.pid, signal.SIGTERM)
    _wait_for_exit(a.pid)
    assert all(not read_watch_status(root).running for root in roots)


@pytest.mark.parametrize("backend", ["shared-polling", "shared-events"])
def test_missing_session_never_signals_the_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backend: str
) -> None:
    status = replace(read_watch_status(tmp_path), running=True, pid=os.getpid(), backend=backend)
    monkeypatch.setattr(supervisor, "read_watch_status", lambda root: status)
    monkeypatch.setattr(supervisor, "pid_is_running", lambda pid: True)
    monkeypatch.setattr(os, "kill", lambda *args: pytest.fail("signaled shared PID"))
    with pytest.raises(WatchDaemonError, match="Missing"):
        request_watch_stop(tmp_path)


def test_control_directory_must_be_private() -> None:
    directory = shared._directory()
    directory.chmod(0o755)
    try:
        with pytest.raises(PermissionError):
            shared._directory()
    finally:
        directory.rmdir()


def test_reject_different_peer_uid(monkeypatch: pytest.MonkeyPatch) -> None:
    peer, other = socket.socketpair()
    with peer, other:
        uid = os.geteuid()
        monkeypatch.setattr(os, "geteuid", lambda: uid + 1)
        with pytest.raises(PermissionError):
            shared._check_peer(peer)


@pytest.mark.slow
def test_independent_mcp_clients_share_automatic_host(roots: tuple[Path, Path]) -> None:
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent

    async def navigate(root: Path) -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-P", "-m", "synapse", "serve", "--workspace", str(root)],
            env={**os.environ, "_SYNAPSE_PROBE": "1"},
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            reply = await client.call_tool("synapse_orient", {"terms": ["before"]})
            assert not reply.isError
            assert any(isinstance(c, TextContent) and "s_" in c.text for c in reply.content)

    async def run() -> None:
        async with asyncio.timeout(30), asyncio.TaskGroup() as group:
            for root in roots * 2:
                group.create_task(navigate(root))

    asyncio.run(run())
    first, second = map(read_watch_status, roots)
    assert first.pid == second.pid and pid_is_running(first.pid)
    assert first.shared_session and first.shared_session != second.shared_session
    request_watch_stop(roots[0])
    assert wait_for_watch_to_stop(roots[0])
    assert watch_is_running(roots[1])


@pytest.mark.slow
def test_event_choice_is_per_shared_workspace(
    roots: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("watchfiles")
    left, right = roots
    first = ensure_watch_daemon(left, poll_interval_s=60)
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    second = ensure_watch_daemon(right, poll_interval_s=60)
    assert first.pid == second.pid
    assert first.backend == "shared-polling" and second.backend == "shared-events"
    index = SymbolIndex(db_file_path(right), read_only=True)
    (right / "worker.py").write_text("def after_event(): pass\n")
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and not index.search_symbols("after_event"):
        time.sleep(0.02)
    assert index.search_symbols("after_event")
    assert not index.search_symbols("before")
    request_watch_stop(right)
    assert wait_for_watch_to_stop(right)
    assert watch_is_running(left)


@pytest.mark.slow
def test_default_start_with_live_legacy_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    source = root / "example.py"
    source.write_text("def previous(): pass\n")
    with monkeypatch.context() as legacy:
        legacy.setenv("SYNAPSE_SHARED_WATCH", "0")
        index_workspace(root)
        original = ensure_watch_daemon(root, poll_interval_s=60)
        donor = db_file_path(root)
    try:
        assert original.pid and not original.shared_session
        source.write_text("def after_upgrade(): pass\n")
        ensure_navigation_ready(root)
        current = read_watch_status(root)
        assert current.running and current.shared_session and current.pid != original.pid
        assert donor.exists() and not donor.samefile(db_file_path(root))
        index = SymbolIndex(db_file_path(root), read_only=True)
        assert index.search_symbols("after_upgrade") and not index.search_symbols("previous")
        assert pid_is_running(original.pid)
    finally:
        try:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)
        finally:
            monkeypatch.setenv("SYNAPSE_SHARED_WATCH", "0")
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


def test_shared_host_rejects_different_queries_from_same_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = shared._settings()
    monkeypatch.setattr(references, "PACKAGED_QUERIES", {})
    assert settings != shared._settings()


@pytest.mark.slow
def test_changed_settings_wait_for_empty_host(
    roots: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    left, right = roots
    original = ensure_watch_daemon(left)
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "12")
    with pytest.raises(WatchDaemonError, match="settings"):
        ensure_watch_daemon(right)
    assert watch_is_running(left)
    request_watch_stop(left)
    assert wait_for_watch_to_stop(left)
    fresh = ensure_watch_daemon(right)
    assert fresh.running and fresh.shared_session and fresh.pid != original.pid
