"""Offline checks for the research selector's MSBuild host gate."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.host63 import BUILD_HOST, select
from synapse.core.watch import project


@pytest.mark.skipif(os.name != "posix", reason="POSIX replay with links")
def test_roslyn_requires_its_own_build_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path.resolve()
    data, root = base / "data", base / "project"
    root.mkdir()
    manifest = root / "Project.csproj"
    manifest.touch()
    slot = data / "managed/csharp/v1"
    host = slot / BUILD_HOST
    host.parent.mkdir(parents=True)
    helper = slot / "RoslynProject.dll"
    helper.touch()
    (slot.parent / "active").write_bytes(b"v1")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(data))
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with (
        patch.object(project, "_csharp_workspace") as probe,
        patch.object(project, "project_workspace") as fixed,
    ):
        assert select(root) is None
        local = root / host.name
        local.touch()
        host.symlink_to(local)
        assert select(root) is None
        host.unlink()
        host.touch()
        mixed = root / "go.mod"
        mixed.touch()
        assert select(root) is None
        mixed.unlink()
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(base))
        assert select(root) is None
        probe.assert_not_called()
        fixed.assert_not_called()
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        assert select(root) is probe.return_value
        probe.assert_called_once_with(root, manifest.name, helper)
