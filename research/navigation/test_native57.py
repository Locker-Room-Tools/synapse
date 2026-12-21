import os
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.host57 import discover
from synapse.core.watch import project


@pytest.mark.skipif(os.name != "posix", reason="POSIX host layouts")
@pytest.mark.parametrize("rust", [True, False])
def test_untrusted_tools_never_reach_probes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rust: bool
) -> None:
    root = tmp_path.resolve() / "repo"
    root.mkdir()
    manifest = "Cargo.toml" if rust else "tsconfig.json"
    (root / manifest).touch()
    data = root.parent / "data"
    (data / "typescript").mkdir(parents=True)
    (data / "typescript/calls.cjs").touch()
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(data))
    tool = Path("rust-analyzer" if rust else "typescript/lib/typescript.js")
    host = root.parent / "host"
    for folder in (root, host):
        (folder / tool).parent.mkdir(parents=True, exist_ok=True)
        (folder / tool).touch()
        if not rust:
            (folder / "typescript/package.json").write_text(
                '{"name":"typescript","version":"6.0.3"}'
            )
    alias = root.parent / "alias"
    alias.symlink_to(root, target_is_directory=True)
    factory = "_rust_workspace" if rust else "_typescript_workspace"
    with patch.object(project, factory, return_value=None) as probe:
        monkeypatch.setenv("REPLAY_TOOL_DIRS", str(host))
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root.parent))
        assert discover(root) is None
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        other = root / "go.mod"
        other.touch()
        assert discover(root) is None
        other.unlink()
        monkeypatch.setenv("REPLAY_TOOL_DIRS", os.pathsep.join(map(str, (root, alias, host))))
        assert discover(root) is None
        probe.assert_called_once()
        assert host / tool in probe.call_args.args
        probe.reset_mock()
        (host / tool).unlink()
        (host / tool).symlink_to(root / tool)
        assert discover(root) is None
        probe.assert_not_called()
