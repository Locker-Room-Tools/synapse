"""Integration controls for cancellation and live workspace review."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation import review_mcp
from research.navigation.test_change_impact import _commit, _git
from synapse.core.index import SymbolIndex
from synapse.core.indexing import hash_source, index_workspace
from synapse.core.watch import ensure_watch_daemon, read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_dir_path, db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Git review")


def test_active_watcher_keeps_ownership(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "host"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    monkeypatch.delenv("SYNAPSE_WORKTREE_REUSE", raising=False)
    monkeypatch.delenv("SYNAPSE_SHARED_WATCH", raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    module = root / "lib.py"
    module.write_text("def f(): return 1\n")
    (root / "test_lib.py").write_text("from lib import f\ndef test_f(): f()\n")
    _commit(root)
    index_workspace(root, force=True)
    donor = data_dir_path(root)
    index = SymbolIndex(db_file_path(root), read_only=True)

    def update(value: int) -> None:
        text = f"def f(): return {value}\n"
        module.write_text(text)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            with index.read_session() as reads:
                if reads.all_content_hashes()["lib.py"] == hash_source(text.encode()):
                    return
            time.sleep(0.05)
        pytest.fail("watcher did not publish edit")

    try:
        status = ensure_watch_daemon(root, poll_interval_s=1)
        assert status.running
        update(2)
        with monkeypatch.context() as env:
            env.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "private"))
            session = review_mcp.ReviewSession(root, "HEAD", donor)
            with patch.object(review_mcp, "index_workspace", wraps=index_workspace) as build:
                first = json.loads(review_mcp._reply(session, None, None, None))
                assert first["direct"]
                build.assert_called_once_with(root, force=False)
        update(3)
        assert read_watch_status(root).pid == status.pid
        old = json.loads(review_mcp._reply(session, None, first["snapshot"], ["0"]))
        assert old["rejected"] == "checkout changed, restart review"
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


async def _cancel(root: Path, private: Path) -> None:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "research.navigation.review_mcp",
        str(root),
        "--fresh",
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "TMPDIR": str(private)},
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    assert proc.stdin and proc.stdout
    writer, reader = proc.stdin, proc.stdout

    async def send(method: str, params: dict[str, object], seq: int | None = None) -> None:
        message: dict[str, object] = {"jsonrpc": "2.0", "method": method, "params": params}
        if seq is not None:
            message["id"] = seq
        writer.write(json.dumps(message).encode() + b"\n")
        await writer.drain()

    try:
        async with asyncio.timeout(30):
            await send(
                "initialize",
                dict(
                    protocolVersion="2025-03-26",
                    capabilities={},
                    clientInfo=dict(name="test", version="1"),
                ),
                1,
            )
            assert "result" in json.loads(await reader.readline())
            await send("notifications/initialized", {})
            args: dict[str, object] = dict(name="synapse_review", arguments={})
            await send("tools/call", args, 2)
            while not list(private.rglob("watch.lock")):
                await asyncio.sleep(0.01)
            await send("notifications/cancelled", dict(requestId=2, reason="stop review"))
            await send("tools/call", args, 3)
            async with asyncio.timeout(6):
                while True:
                    msg = json.loads(await reader.readline())
                    if msg["id"] == 3:
                        break
                    assert msg["id"] == 2 and "error" in msg
            assert "worker stopped" in msg["result"]["content"][0]["text"]
            assert not list(private.rglob("watch.lock"))
    finally:
        writer.close()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except TimeoutError:
            proc.kill()
            await proc.wait()


def test_cancel_private_build_over_stdio(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    private = tmp_path / "private"
    root.mkdir()
    private.mkdir()
    _git(root, "init", "-q")
    for n in range(120):
        (root / f"demo{n}.py").write_text("".join(f"def f{i}(): return {n}\n" for i in range(100)))
    _commit(root)
    asyncio.run(_cancel(root, private))
    assert not list(private.rglob("*.db"))


def test_worker_deadline_reaps_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def run() -> None:
        worker = review_mcp.ReviewWorker(tmp_path, "HEAD", None, str(tmp_path))
        worker.command = [sys.executable, "-c", "import time; time.sleep(20)"]
        async with asyncio.timeout(5):
            result = json.loads(await worker.request(None, None, None))
        assert "timed out" in result["rejected"]
        assert worker.closed and worker.process is None

    monkeypatch.setattr(review_mcp, "MAX_REQUEST_SECONDS", 0.15)
    asyncio.run(run())
