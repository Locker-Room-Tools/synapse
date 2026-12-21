from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

from research.navigation.inputs40 import LIMIT, MANIFEST, Inputs, Tree, inventory, selected
from synapse.core.watch.project import _inputs


@pytest.mark.parametrize(
    "name",
    [
        "src/tsconfig.json",
        "node_modules/pkg/tsconfig.json",
        "go.mod",
        "Cargo.toml",
        "pyrightconfig.json",
        "other.csproj",
        "src/jsconfig.json",
        "src/a.jsx",
        "src/a.js",
    ],
)
def test_rejected_like_whole_tree(tmp_path: Path, name: str) -> None:
    (tmp_path / MANIFEST).write_text("{}")
    (tmp_path / "package.json").write_text("{}")
    other = tmp_path / name
    other.parent.mkdir(parents=True, exist_ok=True)
    other.touch()
    with pytest.raises(ValueError):
        _inputs(tmp_path, MANIFEST)
    with pytest.raises(ValueError):
        inventory(tmp_path)


def test_tsx_scope_expanded_since_cycle_40(tmp_path: Path) -> None:
    (tmp_path / MANIFEST).write_text("{}")
    (tmp_path / "view.tsx").touch()
    assert _inputs(tmp_path, MANIFEST)["view.tsx"] == b""
    with pytest.raises(ValueError):
        inventory(tmp_path)


def test_entries_and_boundary(tmp_path: Path) -> None:
    (tmp_path / MANIFEST).write_text("{}")
    deps = tmp_path / "node_modules"
    deps.mkdir()
    assert inventory(tmp_path) == {MANIFEST: False, "node_modules": True}
    (deps / "lib.js").touch()
    with pytest.raises(ValueError, match="boundary"):
        inventory(tmp_path)
    (tmp_path / "package.json").write_text("{}")
    assert inventory(tmp_path)["node_modules/lib.js"] is False
    for i in range(LIMIT - 4):
        (tmp_path / str(i)).touch()
    assert len(inventory(tmp_path)) == LIMIT
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="Entry limit"):
        inventory(tmp_path)


def test_directory_replaced_by_link(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / MANIFEST).write_text("{}")
    src = root / "src"
    src.mkdir()
    assert inventory(root)["src"]
    outside = tmp_path / "outside"
    src.rename(outside)
    src.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="Linked"):
        inventory(root)
    with pytest.raises(ValueError):
        _inputs(root, MANIFEST)


def test_negative_lookups_and_membership() -> None:
    tree = {MANIFEST: False, "src": True}
    trace: list[list[object]] = [
        ["read", MANIFEST, "{}"],
        ["dir", "src/node_modules", False],
        ["read", "src/absent", None],
        ["file", "src/package.json", False],
        ["list", "src", {"files": [], "directories": []}],
    ]
    assert selected(tree, trace) == {MANIFEST: b"{}"}
    for name in ("node_modules", "absent", "package.json", "extra.ts"):
        with pytest.raises(ValueError, match="Inconsistent"):
            selected({**tree, f"src/{name}": name == "node_modules"}, trace)


def test_late_discovery_discarded_even_after_restore(tmp_path: Path) -> None:
    (tmp_path / MANIFEST).write_text("{}")
    started, release = Event(), Event()

    def delayed(tree: Tree) -> dict[str, bytes]:
        started.set()
        assert release.wait(5)
        return {MANIFEST: b"{}"}

    with ThreadPoolExecutor(max_workers=1) as pool:
        inputs = Inputs(tmp_path, pool, delayed)
        with pytest.raises(ValueError, match="Discovering"):
            inputs()
        assert started.wait(5)
        job = inputs.job
        assert job is not None
        extra = tmp_path / "extra.ts"
        extra.touch()
        with pytest.raises(ValueError, match="Membership"):
            inputs()
        extra.unlink()
        release.set()
        job.result(timeout=5)
        with pytest.raises(ValueError, match="Membership"):
            inputs()
        assert inputs.job is None
