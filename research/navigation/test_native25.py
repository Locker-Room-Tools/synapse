"""Close an SDK session during a controlled export without requiring a Rust installation."""

import asyncio
import os
import sys
from pathlib import Path

import pytest

from research.navigation.native25 import MODULE, group_exists, session
from synapse.core.watch.state import pid_is_running
from tests.core.semantics.test_rust_producer import script


@pytest.mark.slow
@pytest.mark.skipif(os.name != "posix", reason="Uses POSIX executable fixtures and process groups")
def test_stdio_eof_reaps_active_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / "Cargo.toml").write_text('[package]\nname="demo"\nversion="0.1.0"\n')
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    script(tmp_path / "cargo", "assert sys.argv[1]=='metadata'\n")
    analyzer = script(
        tmp_path / "analyzer",
        """
if sys.argv[1]=="--version":
    print("rust-analyzer fixture")
else:
    assert sys.argv[1]=="scip"
    Path("export.pid").write_text(str(os.getpid()))
    time.sleep(20)
""",
    )
    (tmp_path / "release").touch()
    args = [MODULE, "serve", str(root), str(tmp_path), str(analyzer), sys.executable, str(tmp_path)]

    async def close() -> int:
        async with asyncio.timeout(12), session(args, tmp_path / "server.log") as client:
            assert len((await client.list_tools()).tools) == 2
            marker = root / "export.pid"
            while not marker.exists() or not marker.read_text():
                await asyncio.sleep(0.025)
            pid = int(marker.read_text())
            assert group_exists(pid)
            return pid

    active = asyncio.run(close())
    assert (tmp_path / "closed").is_file()
    assert not pid_is_running(int((tmp_path / "pid").read_text()))
    assert not group_exists(active)
