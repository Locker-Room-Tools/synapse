"""An offline Rust update cannot publish partial or unverified tools."""

import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from research.navigation.host60 import inventory, selected
from research.navigation.host88 import install

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX host experiment")


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "extra",
        "modified",
        "mode",
        "linked",
        "hardlink",
        "fifo",
        "occupied",
        "project",
        "pointer",
        "slot",
        "probe",
        "changed-after-probe",
    ],
)
def test_failed_rust_update_preserves_selection(tmp_path: Path, case: str) -> None:
    base = tmp_path.resolve()
    root, store, artifact = base / "project", base / "managed/rust", base / "approved"
    root.mkdir()
    one = store / "v1"
    one.mkdir(parents=True)
    (one / "rust-analyzer").write_bytes(b"old")
    original = inventory(one)
    pointer = store / "active"
    pointer.write_bytes(b"v1")
    analyzer = artifact / "rust-analyzer"
    decoder = artifact / "scip/node_modules/decoder.js"
    decoder.parent.mkdir(parents=True)
    decoder.write_bytes(b"decoder")
    analyzer.write_bytes(b"approved")
    analyzer.chmod(0o500)
    expected = inventory(artifact)
    two = store / "v2"
    slot = "v2"
    if case == "missing":
        decoder.unlink()
    elif case == "extra":
        (artifact / "unexpected").touch()
    elif case == "modified":
        decoder.write_bytes(b"changed")
    elif case == "mode":
        analyzer.chmod(0o400)
    elif case == "linked":
        local = decoder.rename(root / "decoder.js")
        decoder.symlink_to(local)
    elif case == "hardlink":
        (root / "alias").hardlink_to(decoder)
    elif case == "fifo":
        os.mkfifo(artifact / "pipe")
    elif case == "occupied":
        two.mkdir()
        (two / "keep").write_bytes(b"busy")
    elif case == "project":
        artifact = artifact.rename(root / "tools")
    elif case == "pointer":
        pointer.write_bytes(b"../v1")
    elif case == "slot":
        slot = "../v2"
    before = pointer.stat().st_ino, pointer.read_bytes()

    async def preflight(data: Path) -> None:
        assert data != base and selected(data / "managed/rust") == data / "managed/rust/v2"
        assert selected(store) == one and not two.exists()
        if case == "probe":
            raise ValueError("No verified path")
        assert case == "changed-after-probe"
        (data / "managed/rust/v2/rust-analyzer").unlink()

    check = AsyncMock(side_effect=preflight)
    with pytest.raises(ValueError):
        asyncio.run(install(root, store, slot, artifact, expected, check))
    assert check.await_count == int(case in ("probe", "changed-after-probe"))
    assert before == (pointer.stat().st_ino, pointer.read_bytes())
    assert inventory(one) == original
    if case == "occupied":
        assert (two / "keep").read_bytes() == b"busy"
    else:
        assert not two.exists()
