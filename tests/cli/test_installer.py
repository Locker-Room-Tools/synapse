"""Tests for MCP config install and uninstall helpers."""

import json
import sys
import tomllib
from pathlib import Path

import pytest

from synapse.cli.installer import (
    MANAGED_TOML_BEGIN,
    config_has_mcp_server,
    install_mcp_server,
    uninstall_mcp_server,
)


def test_json_install_merges_and_preserves_sibling_servers(tmp_path: Path) -> None:
    """JSON installs update only the synapse server entry."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "opencode.json"
    target.write_text(
        json.dumps({"mcp": {"other": {"command": ["tool"]}}, "theme": "dark"}),
        encoding="utf-8",
    )

    result = install_mcp_server(
        "opencode",
        workspace,
        scope="project",
        python_executable="/python-for-test",
    )
    second = install_mcp_server(
        "opencode",
        workspace,
        scope="project",
        python_executable="/python-for-test",
    )

    config = json.loads(target.read_text(encoding="utf-8"))
    assert result.action == "updated"
    assert second.action == "unchanged"
    assert config["theme"] == "dark"
    assert config["mcp"]["other"] == {"command": ["tool"]}
    assert config["mcp"]["synapse"]["command"][-2:] == ["--workspace", str(workspace)]
    assert config_has_mcp_server("opencode", workspace, scope="project")


def test_json_install_refuses_to_overwrite_different_synapse_entry(
    tmp_path: Path,
) -> None:
    """Existing synapse entries are protected unless force is explicit."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / ".mcp.json"
    target.write_text(
        json.dumps({"mcpServers": {"synapse": {"command": "different"}}}),
        encoding="utf-8",
    )

    with pytest.raises(FileExistsError):
        install_mcp_server("claude-code", workspace, scope="project")

    result = install_mcp_server(
        "claude-code",
        workspace,
        scope="project",
        force=True,
        python_executable="/python-for-test",
    )

    config = json.loads(target.read_text(encoding="utf-8"))
    assert result.action == "updated"
    assert config["mcpServers"]["synapse"]["command"] == "/python-for-test"


def test_json_uninstall_removes_only_synapse_entry(tmp_path: Path) -> None:
    """JSON uninstall preserves sibling server entries."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / ".mcp.json"
    target.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "synapse": {"command": "old"},
                    "other": {"command": "tool"},
                }
            }
        ),
        encoding="utf-8",
    )

    result = uninstall_mcp_server("claude-code", workspace, scope="project")

    config = json.loads(target.read_text(encoding="utf-8"))
    assert result.action == "removed"
    assert "synapse" not in config["mcpServers"]
    assert config["mcpServers"]["other"] == {"command": "tool"}


def test_toml_install_uses_managed_block_and_uninstall_strips_it(
    tmp_path: Path,
) -> None:
    """Codex TOML installs are marker-managed and reversible."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / ".codex" / "config.toml"
    target.parent.mkdir()
    target.write_text('[profile]\nname = "default"\n', encoding="utf-8")

    result = install_mcp_server(
        "codex",
        workspace,
        scope="project",
        python_executable="/python-for-test",
    )
    second = install_mcp_server(
        "codex",
        workspace,
        scope="project",
        python_executable="/python-for-test",
    )

    text = target.read_text(encoding="utf-8")
    config = tomllib.loads(text)
    assert result.action == "updated"
    assert second.action == "unchanged"
    assert MANAGED_TOML_BEGIN in text
    assert config["profile"]["name"] == "default"
    assert config["mcp_servers"]["synapse"]["command"] == "/python-for-test"

    uninstall = uninstall_mcp_server("codex", workspace, scope="project")

    assert uninstall.action == "removed"
    assert target.read_text(encoding="utf-8") == '[profile]\nname = "default"\n'


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX virtual environment layout")
@pytest.mark.parametrize("saved_name", ["python", "python3"])
def test_managed_python_alias_in_same_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, saved_name: str
) -> None:
    env = tmp_path / "tool"
    saved = env / "bin" / saved_name
    saved.parent.mkdir(parents=True)
    saved.touch(mode=0o755)
    current = saved.with_name("python3" if saved_name == "python" else "python")
    current.symlink_to(saved)
    monkeypatch.setattr(sys, "prefix", str(env))
    monkeypatch.setattr(sys, "executable", str(current))
    target = install_mcp_server("codex", tmp_path, python_executable=str(saved)).path
    original = b'model = "local"\n' + target.read_bytes()
    target.write_bytes(original)
    stamp = target.stat().st_mtime_ns

    for dry_run in (True, False):
        assert install_mcp_server("codex", tmp_path, dry_run=dry_run).action == "unchanged"
        assert target.read_bytes() == original
        assert target.stat().st_mtime_ns == stamp


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX virtual environment layout")
@pytest.mark.parametrize(
    "change",
    ["environment", "binary", "missing", "override", "args", "root", "settings", "unmanaged"],
)
def test_managed_python_alias_does_not_hide_conflicts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    env = tmp_path / "tool"
    current = env / "bin" / "python3"
    current.parent.mkdir(parents=True)
    current.touch(mode=0o755)
    saved = current.with_name("python")
    if change == "environment":
        saved = tmp_path / "other" / "bin" / "python"
        saved.parent.mkdir(parents=True)
    if change == "binary":
        saved.touch(mode=0o755)
    elif change != "missing":
        saved.symlink_to(current)
    monkeypatch.setattr(sys, "prefix", str(env))
    monkeypatch.setattr(sys, "executable", str(current))
    target = install_mcp_server("codex", tmp_path, python_executable=str(saved)).path
    content = target.read_text(encoding="utf-8")
    if change == "args":
        content = content.replace('"serve"', '"other"')
    elif change == "root":
        content = content.replace(json.dumps(str(tmp_path)), json.dumps(str(tmp_path / "other")))
    elif change == "settings":
        content += '\nenv = { USER_SETTING = "keep" }\n'
    elif change == "unmanaged":
        content = "\n".join(line for line in content.splitlines() if not line.startswith("#"))
    target.write_text(content, encoding="utf-8")
    override = str(current) if change == "override" else None
    for dry_run in (True, False):
        with pytest.raises(FileExistsError):
            install_mcp_server("codex", tmp_path, python_executable=override, dry_run=dry_run)
        assert target.read_text(encoding="utf-8") == content


def test_toml_dry_run_writes_nothing(tmp_path: Path) -> None:
    """Dry-run returns the would-be TOML without creating the config file."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    result = install_mcp_server("codex", workspace, scope="project", dry_run=True)

    assert result.action == "would-create"
    assert MANAGED_TOML_BEGIN in result.content_preview
    assert not (workspace / ".codex" / "config.toml").exists()


def test_toml_uninstall_deletes_emptied_file(tmp_path: Path) -> None:
    """A Codex config created solely for Synapse is removed on uninstall."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    install_mcp_server("codex", workspace, scope="project")

    result = uninstall_mcp_server("codex", workspace, scope="project")

    assert result.action == "removed"
    assert not (workspace / ".codex" / "config.toml").exists()


def test_codex_default_scope_isolated_across_multiple_workspaces(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default Codex installs pin each project without overwriting a shared user config."""
    home = tmp_path / "home"
    user_config = home / ".codex" / "config.toml"
    user_config.parent.mkdir(parents=True)
    user_config.write_text('[model]\nname = "shared"\n', encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    workspaces = [tmp_path / "first", tmp_path / "second"]
    for workspace in workspaces:
        workspace.mkdir()
        install_mcp_server("codex", workspace, python_executable="/python-for-test")

    first_config = tomllib.loads(
        (workspaces[0] / ".codex" / "config.toml").read_text(encoding="utf-8")
    )
    second_config = tomllib.loads(
        (workspaces[1] / ".codex" / "config.toml").read_text(encoding="utf-8")
    )
    assert first_config["mcp_servers"]["synapse"]["args"][-1] == str(workspaces[0])
    assert second_config["mcp_servers"]["synapse"]["args"][-1] == str(workspaces[1])
    assert user_config.read_text(encoding="utf-8") == '[model]\nname = "shared"\n'
