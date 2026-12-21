"""Offline activation controls without the replay wheel or compiler caches."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.host60 import activate, inventory, selected


def test_failed_switch_preserves_previous_set_and_unrelated_files(tmp_path: Path) -> None:
    store = tmp_path.resolve()
    first, second = store / "v1", store / "v2"
    for folder in (first, second):
        folder.mkdir()
        (folder / "helper").write_bytes(b"approved")
    unrelated = store / "active.tmp"
    unrelated.write_bytes(b"keep")
    expected = inventory(first)
    assert activate(first, expected)
    before = set(store.iterdir())
    with (
        patch.object(Path, "replace", side_effect=OSError("interrupted")),
        pytest.raises(OSError, match="interrupted"),
    ):
        activate(second, expected)
    assert selected(store) == first
    assert set(store.iterdir()) == before
    assert unrelated.read_bytes() == b"keep"
    assert activate(second, expected)
    (first / "helper").write_bytes(b"modified")
    assert not activate(first, expected)
    assert selected(store) == second


@pytest.mark.skipif(os.name != "posix", reason="POSIX link controls")
def test_pointer_and_set_must_be_local(tmp_path: Path) -> None:
    store = tmp_path.resolve() / "store"
    store.mkdir()
    project = store.parent / "repo"
    project.mkdir()
    pointer = store / "active"
    assert selected(store) is None
    pointer.write_text("../repo")
    assert selected(store) is None
    pointer.write_text("v1")
    assert selected(store) is None
    (store / "v1").symlink_to(project, target_is_directory=True)
    assert selected(store) is None
    (store / "v2").mkdir()
    (project / "pick").write_text("v2")
    pointer.unlink()
    pointer.symlink_to(project / "pick")
    assert selected(store) is None
    link = store / "v2/helper"
    link.symlink_to(project / "pick")
    with pytest.raises(ValueError):
        inventory(store / "v2")
