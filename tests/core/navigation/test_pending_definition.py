"""Only explicit Roslyn lookups may join an existing analysis."""

import asyncio
import json
import os
from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path

import pytest

from synapse.core.navigation import await_call_use, inspect_symbols
from synapse.core.trust import SESSION_GRANT, set_workspace_trust
from synapse.core.watch import PathOwners
from tests.core.navigation.test_published_call import published_overload


@pytest.mark.parametrize("event", ["publish", "replace", "edit", "revoke", "cancel", "timeout"])
def test_pending_definition(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str) -> None:
    root = tmp_path.resolve() / "project"
    root.mkdir(mode=0o700)
    index, request, host, target = published_overload(root)
    if event == "revoke" and os.name == "posix":
        monkeypatch.delenv(SESSION_GRANT, raising=False)
        monkeypatch.setenv("SYNAPSE_DATA_DIR", str(root.parent / "profile"))
        set_workspace_trust(root, revoke=False)
    else:
        monkeypatch.setenv(SESSION_GRANT, str(root))
    owners = PathOwners(root, {"csharp": host})
    batch = host._published
    host._published = host._calls = None
    job: Future[None] = Future()
    host._pending = job
    if event == "timeout":
        monkeypatch.setattr("synapse.core.navigation.call_definition._ROSLYN_WAIT_SECONDS", 0)

    async def exercise() -> None:
        task = asyncio.create_task(await_call_use(index, owners, request.symbols[0], 59, 28))
        await asyncio.sleep(0)
        assert not task.done()
        assert "published_calls" not in json.loads(
            inspect_symbols(index, request, workspace_root=root, workspace=owners)
        )
        if event == "cancel":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert not job.cancelled()
            return
        if event == "replace":
            assert host._requested
            host._requested = replace(host._requested, generation="two")
        if event != "timeout":
            host._published = batch
            job.set_result(None)
        if event == "edit":
            (root / "Fees.cs").write_text("class Fees {}")
        if event == "revoke":
            if os.name == "posix":
                set_workspace_trust(root, revoke=True)
            else:
                monkeypatch.setenv(SESSION_GRANT, "")
        page = json.loads(await task)
        if event == "publish":
            assert page["definition"]["h"] == target
        else:
            assert page["definition_rejected"] == ("untrusted" if event == "revoke" else "pending")
            assert "definition" not in page
            assert not job.cancelled()

    asyncio.run(exercise())


def test_unscoped_roslyn_does_not_wait(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv(SESSION_GRANT, str(root))
    index, request, host, _ = published_overload(root)
    host._path_languages = ()
    host._published = host._calls = None
    host._pending = Future()
    monkeypatch.setattr("synapse.core.navigation.call_definition._ROSLYN_WAIT_SECONDS", 0)
    page = json.loads(asyncio.run(await_call_use(index, host, request.symbols[0], 59, 28)))
    assert page["definition_rejected"] == "unavailable"
