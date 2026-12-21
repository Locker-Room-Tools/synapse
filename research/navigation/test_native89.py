"""Check per-family staging and interrupted selection without Node or package caches."""

import asyncio
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.host60 import inventory, selected
from research.navigation.host88 import install

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX host experiment")


@pytest.mark.parametrize(("family", "peer"), [("typescript", "python"), ("python", "typescript")])
def test_independent_activation(tmp_path: Path, family: str, peer: str) -> None:
    base = tmp_path.resolve()
    root, artifact = base / "project", base / "artifact"
    root.mkdir()
    artifact.mkdir()
    (artifact / "tool").write_text("new")
    store, other = base / "managed" / family, base / "managed" / peer
    for folder in (store, other):
        (folder / "v1").mkdir(parents=True)
        (folder / "v1/tool").write_text("old")
        (folder / "active").write_bytes(b"v1")
    before = (other / "active").stat().st_ino
    expected = inventory(artifact)

    async def verify(data: Path) -> None:
        pending = data / "managed" / family
        assert selected(pending) == pending / "v2"
        assert inventory(pending / "v2") == expected
        assert not (data / "managed" / peer).exists()
        assert selected(store) == store / "v1" and selected(other) == other / "v1"

    replace = Path.replace

    def interrupt(source: Path, target: Path) -> Path:
        if target == store / "active":
            raise OSError("cutover failed")
        return replace(source, target)

    with patch.object(Path, "replace", interrupt), pytest.raises(OSError, match="cutover failed"):
        asyncio.run(install(root, store, "v2", artifact, expected, verify))
    assert selected(store) == store / "v1"
    staged = (store / "v2/tool").stat().st_ino
    asyncio.run(install(root, store, "v2", artifact, expected, verify))
    assert selected(store) == store / "v2" and (store / "v2/tool").stat().st_ino == staged
    assert selected(other) == other / "v1" and (other / "active").stat().st_ino == before
    assert (store / "v1/tool").read_text() == (other / "v1/tool").read_text() == "old"
