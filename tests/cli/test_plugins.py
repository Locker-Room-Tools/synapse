"""Check the self-contained marketplace bundle against the CLI distribution."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from plugins.synapse import bootstrap
from synapse.cli.adapters import MANAGED_SKILL_RELATIVE_PATHS, SYNAPSE_SKILL

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins" / "synapse"


def test_marketplaces_share_one_portable_server() -> None:
    codex = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
    claude = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert codex["name"] == claude["name"] == "locker-room-tools"
    (first,) = codex["plugins"]
    (second,) = claude["plugins"]
    assert first["source"] == {"source": "local", "path": second["source"]}
    assert ROOT / second["source"] == PLUGIN
    manifest = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
    other = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    assert first["name"] == second["name"] == manifest["name"] == other["name"] == "synapse"
    assert manifest["version"] == other["version"]
    assert manifest["interface"]["logo"] == other["icon"] == "./assets/icon.png"
    icon = PLUGIN / other["icon"]
    assert icon.resolve().is_relative_to(PLUGIN.resolve())
    assert icon.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert manifest["skills"] == "./skills/"
    assert manifest["mcpServers"] == "./.codex-mcp.json"
    assert "mcpServers" not in other  # Claude Code discovers .mcp.json automatically.
    config = json.loads((PLUGIN / ".mcp.json").read_text(encoding="utf-8"))
    assert config == {"mcpServers": {"synapse": {"command": "${CLAUDE_PLUGIN_ROOT}/launch"}}}
    config = json.loads((PLUGIN / manifest["mcpServers"]).read_text(encoding="utf-8"))
    assert config == {
        "mcpServers": {
            "synapse": {
                "command": "./launch",
                "cwd": ".",
                "env_vars": ["SYNAPSE_TRUSTED_WORKSPACE", "SYNAPSE_CSHARP_PROJECT"],
                "startup_timeout_sec": 270,
            }
        }
    }
    for launcher in ("launch", "launch.cmd"):
        text = (PLUGIN / launcher).read_text(encoding="utf-8")
        assert "--no-config run --no-project --isolated --no-env-file" in text
        assert "bootstrap.py" in text


def test_launcher_preserves_client_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uv = shutil.which("uv")
    if not uv:
        pytest.skip("Launcher smoke requires uv")
    monkeypatch.setenv("UV_OFFLINE", "1")
    if subprocess.run(
        [uv, "--no-config", "python", "find", "--managed-python", "3.12"],
        capture_output=True,
    ).returncode:
        pytest.skip("Launcher smoke requires cached managed Python 3.12")

    bundle = tmp_path / "plugin cache"
    project = tmp_path / "project"
    bundle.mkdir()
    project.mkdir()
    launcher = "launch.cmd" if os.name == "nt" else "launch"
    shutil.copy2(PLUGIN / launcher, bundle / launcher)
    (bundle / "bootstrap.py").write_text(
        "from pathlib import Path\n"
        "import sys\n"
        "assert sys.flags.isolated and sys.flags.no_site\n"
        "print(Path.cwd().name)\n",
        encoding="utf-8",
    )
    for cwd in (project, bundle):
        result = subprocess.run(
            [str(bundle / launcher)],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.stdout.strip() == cwd.name


def test_plugin_skill_matches_the_managed_skill() -> None:
    folder = PLUGIN / "skills" / SYNAPSE_SKILL.name
    assert {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()} == set(
        MANAGED_SKILL_RELATIVE_PATHS
    )
    for name in MANAGED_SKILL_RELATIVE_PATHS:
        path = folder / name
        assert path.resolve().is_relative_to(PLUGIN.resolve())
        assert path.read_bytes() == (SYNAPSE_SKILL / name).read_bytes()


def test_runtime_reuses_newest_verified_version(tmp_path: Path) -> None:
    root = tmp_path / "plugin runtimes"
    for version in ("0.9.9", "0.10.0"):
        runtime = root / version / "venv"
        runtime.mkdir(parents=True)
        (runtime / "module.py").write_text("pass", encoding="ascii")
        (runtime.parent / "sha256").write_text(bootstrap.digest(runtime), encoding="ascii")

    newest = root / "0.10.0" / "venv"
    assert bootstrap.runtime_for(root, "0.9.9") == newest
    (newest / "module.py").write_text("changed", encoding="ascii")
    with pytest.raises(ValueError, match="Unverified"):
        bootstrap.runtime_for(root, "0.9.9")


def test_plugin_preserves_unmanaged_runtime(tmp_path: Path) -> None:
    version = bootstrap.minimum()
    target = tmp_path / version
    target.mkdir()
    notes = target / "notes"
    notes.write_bytes(b"keep")
    with pytest.raises(ValueError, match="Unverified"):
        bootstrap.runtime_for(tmp_path, version)
    assert notes.read_bytes() == b"keep"


def test_invalid_release_pin_fails_before_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin = tmp_path / "requirements.txt"
    pin.write_text("locker-room-tools-synapse-mcp==0.9.0", encoding="ascii")
    monkeypatch.setattr(bootstrap, "PIN", pin)
    with pytest.raises(ValueError, match="release pin"):
        bootstrap.minimum()


@pytest.mark.parametrize("missing", [False, True])
def test_plugin_only_prefetches_missing_grammars(
    monkeypatch: pytest.MonkeyPatch, missing: bool
) -> None:
    from synapse import __version__
    from synapse.core import languages
    from synapse.mcp import server

    calls: list[str] = []
    grammars = [("python",) if missing else (), ()]
    monkeypatch.setattr(languages, "missing_grammars", lambda: grammars.pop(0))
    monkeypatch.setattr(languages, "install_grammars", lambda: calls.append("install"))
    monkeypatch.setattr(server, "run", lambda: calls.append("serve"))
    bootstrap.serve(__version__)
    assert calls == (["install", "serve"] if missing else ["serve"])
