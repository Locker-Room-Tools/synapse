"""Check family selection without compilers, caches or an installed wheel."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.host61 import independent


@pytest.mark.parametrize(
    ("manifest", "family"), [("Cargo.toml", "rust"), ("tsconfig.json", "typescript")]
)
def test_family_selection_uses_fixed_only_before_activation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, manifest: str, family: str
) -> None:
    base = tmp_path.resolve()
    root, data = base / "repo", base / "data"
    root.mkdir()
    (root / manifest).touch()
    store = data / "managed" / family
    slot = store / "v1"
    slot.mkdir(parents=True)
    pointer = store / "active"
    other = data / "managed" / ("rust" if family == "typescript" else "typescript")
    other.mkdir()
    (other / "active").write_text("invalid")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(data))
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(base))
    with (
        patch("research.navigation.host61.project.project_workspace") as fixed,
        patch("research.navigation.host61.discover", return_value=None) as managed,
    ):
        assert independent(root) is None
        fixed.assert_not_called()
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        other_manifest = root / "go.mod"
        other_manifest.touch()
        assert independent(root) is None
        fixed.assert_not_called()
        other_manifest.unlink()
        assert independent(root) is fixed.return_value
        fixed.assert_called_once_with(root)
        fixed.reset_mock()
        for name in ("", "v2", "v1\n", "../v1", "v1" * 100):
            pointer.write_text(name)
            assert independent(root) is None
        managed.assert_not_called()
        pointer.write_text("v1")
        assert independent(root) is None
        managed.assert_called_once_with(root, bundle=slot)
        fixed.assert_not_called()


@pytest.mark.skipif(os.name != "posix", reason="POSIX link controls")
def test_linked_selection_cannot_choose_a_tool_or_fall_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path.resolve()
    root, data = base / "repo", base / "data"
    root.mkdir()
    (root / "Cargo.toml").touch()
    store = data / "managed/rust"
    store.mkdir(parents=True)
    pointer = store / "active"
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(data))
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with (
        patch("research.navigation.host61.project.project_workspace") as fixed,
        patch("research.navigation.host61.discover") as managed,
    ):
        pointer.symlink_to(root / "absent")
        assert independent(root) is None
        pointer.unlink()
        store.rmdir()
        store.symlink_to(root, target_is_directory=True)
        assert independent(root) is None
        fixed.assert_not_called()
        managed.assert_not_called()
