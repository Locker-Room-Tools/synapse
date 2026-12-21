"""Check both sides of the experimental Go directory selection."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.host60 import activate, inventory, selected
from research.navigation.host84 import install
from research.navigation.slots86 import read_slot
from synapse.core.watch.project import _active_bundle

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX host experiment")


@pytest.mark.parametrize(
    "name",
    [
        "",
        "v0",
        "v03",
        "v-3",
        "V3",
        "v３",
        "v3\n",
        "v3\x00",
        "v3/",
        "../v3",
        "/v3",
        "v9999999990",
        "v999999999" + "0" * 1000,
    ],
)
def test_bad_name_never_published(tmp_path: Path, name: str) -> None:
    base = tmp_path.resolve()
    root, store = base / "project", base / "managed/go"
    root.mkdir()
    store.mkdir(parents=True)
    (store / "v1").mkdir()
    (store / "v3").mkdir()
    (store / "v999999999").mkdir()
    pointer = store / "active"
    pointer.write_bytes(b"v1")
    with patch("subprocess.check_output") as run:
        with pytest.raises(ValueError, match="Invalid host destination"):
            install(root, store, name, base / "missing", bytes(32), {}, sdk=base / "sdk")
        run.assert_not_called()
    assert pointer.read_bytes() == b"v1"
    pointer.write_bytes(name.encode())
    with pytest.raises(ValueError if name.isascii() else UnicodeDecodeError):
        read_slot(pointer, extended=True)
    assert selected(store, extended=True) is None
    with pytest.raises(ValueError):
        _active_bundle(root, store)


@pytest.mark.parametrize("name", ["v1", "v2", "v3", "v10", "v999999999"])
def test_extended_selection_is_explicit(tmp_path: Path, name: str) -> None:
    base = tmp_path.resolve()
    store = base / "managed/rust"
    folder = store / name
    folder.mkdir(parents=True)
    (folder / "helper").write_bytes(b"approved")
    expected = inventory(folder)
    assert activate(folder, expected, extended=True)
    assert selected(store, extended=True) == folder
    if name in ("v1", "v2"):
        assert selected(store) == folder
        assert _active_bundle(base / "project", store) == folder
    else:
        assert not activate(folder, expected)
        assert selected(store) is None
        with pytest.raises(ValueError):
            _active_bundle(base / "project", store)


@pytest.mark.parametrize("link", ["pointer", "hardlink", "directory"])
def test_linked_selection_cannot_be_repaired_by_update(tmp_path: Path, link: str) -> None:
    base = tmp_path.resolve()
    root, store = base / "project", base / "managed/go"
    root.mkdir()
    store.mkdir(parents=True)
    pointer = store / "active"
    local = root / "pick"
    local.write_bytes(b"v3")
    if link == "directory":
        pointer.write_bytes(b"v3")
        (store / "v3").symlink_to(root)
    else:
        (store / "v3").mkdir()
        if link == "pointer":
            pointer.symlink_to(local)
        else:
            pointer.hardlink_to(local)
    assert selected(store, extended=True) is None
    with pytest.raises(ValueError, match="Invalid active selection"):
        install(root, store, "v4", base / "missing", bytes(32), {}, sdk=base / "sdk")
    with pytest.raises(ValueError):
        _active_bundle(root, store)
    assert not (store / "v4").exists() and local.read_bytes() == b"v3"
