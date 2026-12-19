import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.inputs41 import MAX_BYTES, Inputs, Project, opened
from synapse.core.semantics import TypeScriptCalls

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX descriptor-relative reads")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    base = tmp_path.resolve() / "workspace"
    (base / "src").mkdir(parents=True)
    (base / "empty").mkdir()
    (base / "tsconfig.json").write_text("{}")
    (base / "src/a.ts").write_text("first")
    return base


def test_only_inventoried_regular_files(root: Path) -> None:
    project = Project.scan(root)
    assert project.tree["empty"] is True
    assert project.read("src/a.ts", 5) == b"first"
    for name in ("../other", str(root / "src/a.ts"), "src/../src/a.ts", "empty", "absent"):
        with pytest.raises(ValueError, match="Unknown"):
            project.read(name, MAX_BYTES)
    with pytest.raises(ValueError, match="limit"):
        project.read("src/a.ts", 4)
    (root / "src/a.ts").unlink()
    with pytest.raises(FileNotFoundError):
        project.read("src/a.ts", MAX_BYTES)


@pytest.mark.parametrize("part", ["src/a.ts", "src"])
def test_swapped_link_never_followed(root: Path, part: str) -> None:
    project = Project.scan(root)
    outside = root.parent / "outside"
    (root / part).rename(outside)
    (root / part).symlink_to(outside)
    with pytest.raises(OSError):
        project.read("src/a.ts", MAX_BYTES)
    with pytest.raises(ValueError, match="Linked"):
        Project.scan(root)


def test_hard_link(root: Path) -> None:
    (root.parent / "outside").hardlink_to(root / "src/a.ts")
    with pytest.raises(ValueError, match="linked"):
        Project.scan(root).read("src/a.ts", MAX_BYTES)


def test_parent_replaced_during_read(root: Path) -> None:
    project = Project.scan(root)

    @contextmanager
    def swap(path: Path) -> Iterator[int]:
        with opened(path) as fd:
            if not (root / "old").exists():
                path.parent.rename(root / "old")
                path.parent.mkdir()
                path.write_bytes(b"first")
            yield fd

    with (
        patch("research.navigation.inputs41.opened", swap),
        pytest.raises(ValueError, match="Replaced"),
    ):
        project.read("src/a.ts", MAX_BYTES)


def test_same_size_replacement(root: Path) -> None:
    project = Project.scan(root)
    new = root / "temp"
    new.write_bytes(b"other")
    new.replace(root / "src/a.ts")
    with pytest.raises(ValueError, match="Changed"):
        project.read("src/a.ts", MAX_BYTES)


def test_failed_discovery_waits_for_change(root: Path) -> None:
    query = TypeScriptCalls(root, root, root)
    with (
        ThreadPoolExecutor(max_workers=1) as pool,
        patch(
            "research.navigation.inputs41.discover", side_effect=ValueError("bad input")
        ) as worker,
    ):
        inputs = Inputs(root, pool, query)
        with pytest.raises(ValueError, match="Discovering"):
            inputs()
        assert inputs.job
        assert inputs.job.exception(timeout=5)
        for _ in range(10):
            with pytest.raises(ValueError, match="bad input"):
                inputs()
        assert worker.call_count == 1
        (root / "src/a.ts").write_bytes(b"edited")
        with pytest.raises(ValueError, match="Retry after edit"):
            inputs()
        with pytest.raises(ValueError, match="Discovering"):
            inputs()
        assert inputs.attempts == 2
