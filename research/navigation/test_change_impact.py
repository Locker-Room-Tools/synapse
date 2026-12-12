"""Small Git replay with known declaration changes and test paths."""

import subprocess
from pathlib import Path
from typing import Any

import pytest

from research.navigation.change_impact import impact
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_file_path


def test_checkout_impact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "repo"
    tests = root / "tests"
    tests.mkdir(parents=True)
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")

    def git(*args: str) -> None:
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=root, check=True)

    git("init", "-q")
    module = tests / "test_unit.py"
    source = (
        "def target(): return 1\n"
        "def helper(): return target()\n"
        "def test_direct(): target()\n"
        "def test_nested(): helper()\n"
        "def test_ref(): return target\n"
        "def test_other(): pass\n"
        "def update(value): return value\n"
        "def obsolete(): pass\n"
    )
    module.write_text(source)
    (root / "old.py").write_text("def moved(): pass\n")
    (root / "gone.py").write_text("def removed(): pass\n")
    (tests / "test_possible.py").write_text("def test_possible(): target()\n")
    git("add", ".")
    git(
        "-c",
        "user.name=Replay",
        "-c",
        "user.email=replay@example.org",
        "commit",
        "-qm",
        "base",
        "--no-gpg-sign",
    )
    git("mv", "old.py", "new.py")
    (root / "gone.py").unlink()
    module.write_text(source.replace("return 1", "return 2"))
    git("add", "tests")
    module.write_text(
        module.read_text()
        .replace("update(value)", "update(value=1)")
        .replace("def obsolete(): pass\n", "")
    )
    (root / "extra.py").write_text("def fresh(): pass\n")
    (root / "notes.md").write_text("unindexed\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    report: dict[str, Any] = impact(root, "HEAD", index)
    assert not report["coverage"]["exhaustive"] and not report["coverage"]["files_omitted"]
    symbols = {s["name"]: s for f in report["files"] for s in f.get("symbols", [])}
    assert {k: v["change"] for k, v in symbols.items()} == {
        "target": "body",
        "update": "signature",
        "obsolete": "deleted",
        "fresh": "added",
        "removed": "deleted",
        "moved": "moved",
    }
    assert "h" not in symbols["removed"]
    assert any(f.get("gap") and f["after"] == "notes.md" for f in report["files"])
    paths = symbols["target"]["tests"]
    assert [(t["test"], [e[2] for e in t["via"]]) for t in paths["candidates"]] == [
        ("test_direct", [3]),
        ("test_nested", [4, 2]),
    ], paths
    assert [t["test"] for t in paths["unverified"]] == ["test_possible"]
    module.write_text("def newer(): pass\n")
    stale: dict[str, Any] = impact(root, "HEAD", index)
    assert any(
        f.get("gap") == "stale or unindexed file" and f["after"] == "tests/test_unit.py"
        for f in stale["files"]
    )
