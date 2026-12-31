"""Only the explicit host CLI can persist a project execution grant."""

import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import anyio
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from synapse.cli.main import main
from synapse.core.trust import SESSION_GRANT, is_trusted, trusted_roots
from synapse.core.watch import project_workspace
from synapse.core.workspace import data_root
from synapse.mcp import server
from synapse.mcp.workspace import PluginWorkspace
from tests.core.navigation.test_backend_path import ready, setup_project
from tests.mcp.test_backend_path import path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX host storage")


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    base = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(base / "profile"))
    monkeypatch.delenv(SESSION_GRANT, raising=False)
    monkeypatch.delenv("SYNAPSE_CSHARP_PROJECT", raising=False)
    monkeypatch.delenv("_SYNAPSE_PLUGIN_CWD", raising=False)
    monkeypatch.setenv("_SYNAPSE_PROBE", "1")
    root = base / "my project"
    root.mkdir(mode=0o700)
    monkeypatch.chdir(root)
    return root


def test_grant_survives_a_process_restart_and_revoke(project: Path) -> None:
    def cli(*args: str) -> str:
        return subprocess.check_output(
            [sys.executable, "-I", "-m", "synapse", "trust", *args], text=True
        )

    assert "untrusted" in cli("status", ".")
    assert not data_root().exists()
    assert "Restart" in cli(".")
    assert "trust: trusted" in cli("--status", str(project))
    assert is_trusted(project)
    assert SESSION_GRANT not in os.environ
    assert "untrusted" in cli("revoke", ".")
    assert not is_trusted(project)
    assert "untrusted" in cli("status", ".")


def test_exact_directory_and_session_precedence(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sibling = project.with_name("my project 2")
    child = project / "child"
    for other in (sibling, child):
        other.mkdir(mode=0o700)
    assert main(["trust", "."]) == 0
    assert main(["trust", "."]) == 0
    assert trusted_roots() == {project}
    for other in (sibling, child, project.parent):
        assert not is_trusted(other)
    with monkeypatch.context() as session:
        session.setenv(SESSION_GRANT, str(sibling))
        assert not is_trusted(project) and is_trusted(sibling)
        assert trusted_roots() == {sibling}
        for invalid in ("", ".", f"{project}/."):
            session.setenv(SESSION_GRANT, invalid)
            assert not trusted_roots() and not is_trusted(project)
    assert not is_trusted(sibling) and is_trusted(project)
    assert main(["trust", str(sibling)]) == 0
    assert trusted_roots() == {project, sibling}
    assert main(["trust", "--revoke", "."]) == 0
    assert trusted_roots() == {sibling}


def test_server_does_not_expand_a_grant_via_alias_or_child(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    alias = project.with_name("alias")
    alias.symlink_to(project, target_is_directory=True)
    (project / ".git").mkdir()
    child = project / "child"
    child.mkdir()
    assert main(["trust", "."]) == 0
    monkeypatch.setattr("synapse.mcp.workspace._workspace_root", None)
    with (
        patch.object(FastMCP, "run"),
        patch("synapse.mcp.workspace.project_workspace", return_value=None) as select,
    ):
        server.run(alias)
        monkeypatch.chdir(child)
        server.run()
        select.assert_not_called()
        monkeypatch.chdir(project)
        server.run()
        select.assert_called_once_with(project)


def test_replacement_does_not_inherit_grant(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert main(["trust", "."]) == 0
    monkeypatch.chdir(project.parent)
    with ExitStack() as lifetime:
        plugin = PluginWorkspace(lifetime)
        project.rename(project.with_name("old"))
        project.mkdir(mode=0o700)
        assert not is_trusted(project) and not trusted_roots()
        with patch("synapse.mcp.workspace.select_workspace") as select:
            assert plugin.select(project) is None
            select.assert_not_called()
        assert main(["trust", str(project)]) == 2
        assert main(["trust", "revoke", str(project)]) == 0
        assert main(["trust", str(project)]) == 0
        assert is_trusted(project)


def test_unsafe_roots_and_repository_storage(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    alias = project.with_name("alias")
    alias.symlink_to(project, target_is_directory=True)
    (project / "file").touch()
    (project / "sub").mkdir()
    assert main(["trust"]) == 2
    for invalid in ("", "/", "file", "missing", "sub/..", str(alias), str(alias / "sub")):
        assert main(["trust", invalid]) == 2
    with monkeypatch.context() as shell:
        shell.setenv("PWD", str(alias))
        assert main(["trust", "."]) == 2
    project.chmod(0o777)
    assert main(["trust", "."]) == 2
    project.chmod(0o700)
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(project / ".synapse"))
    assert main(["trust", "."]) == 2
    assert not data_root().exists()
    (project / ".git").mkdir()
    other = project.with_name("sibling")
    other.mkdir(mode=0o700)
    assert main(["trust", str(other)]) == 2
    assert not data_root().exists()
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(alias / "profile"))
    assert main(["trust", str(other)]) == 2
    assert not data_root().exists()


@pytest.mark.parametrize("damage", ["link", "hardlink", "directory", "mode", "invalid", "fifo"])
def test_invalid_storage_never_grants_or_overwrites(project: Path, damage: str) -> None:
    assert main(["trust", "."]) == 0
    store = data_root() / "trust"
    (record,) = store.iterdir()
    copy = project.parent / "original"
    saved = record.read_bytes()
    if damage == "directory":
        store.rename(copy)
        store.symlink_to(copy, target_is_directory=True)
    elif damage == "link":
        record.rename(copy)
        record.symlink_to(copy)
    elif damage == "hardlink":
        copy.hardlink_to(record)
    elif damage == "mode":
        record.chmod(0o644)
    elif damage == "invalid":
        record.write_bytes(saved + b"\n")
    else:
        record.unlink()
        os.mkfifo(record)
    assert not is_trusted(project) and not trusted_roots()
    assert main(["trust", "."]) == 2
    if damage not in ("invalid", "fifo"):
        assert main(["trust", "--revoke", "."]) == 2
        assert record.read_bytes() == saved


@pytest.mark.parametrize("plugin", [False, True])
def test_server_restart_and_structural_fallback(
    project: Path, monkeypatch: pytest.MonkeyPatch, plugin: bool
) -> None:
    monkeypatch.setenv("_SYNAPSE_PLUGIN_CWD", "1" if plugin else "")
    monkeypatch.setattr("synapse.mcp.tools.ensure_navigation_ready", Path)
    monkeypatch.setattr(server, "read_metadata", lambda root: None)
    monkeypatch.setattr("synapse.mcp.workspace._workspace_root", None)
    _, monitor, request = setup_project(project)
    (project / "Cargo.toml").touch()
    (project / ".synapse").mkdir(exist_ok=True)
    (project / ".synapse/config.json").write_text('{"trusted":true}')
    alias = project.with_name("link")
    alias.symlink_to(project, target_is_directory=True)
    launches: list[bool] = []

    def serve(instance: FastMCP, *, transport: str) -> None:
        assert transport == "stdio"
        with pytest.raises(ToolError, match="Unknown argument"):
            anyio.run(
                instance.call_tool, "synapse_orient", dict(workspace_path=str(project), trust=True)
            )
        assert (
            path(instance, alias, request.symbols)["coverage"].get("scope")
            != "verified-backend-calls"
        )
        if plugin:
            assert not monitor._running
        path(instance, project, request.symbols)
        launches.append(monitor._running)
        if monitor._running:
            ready(monitor)
        response = path(instance, project, request.symbols)
        assert response["status"] == "found"
        assert (response["coverage"].get("scope") == "verified-backend-calls") == monitor._running

    monkeypatch.setattr(FastMCP, "run", serve)
    args = ["serve"] if plugin else ["serve", "--workspace", "."]
    with patch("synapse.core.watch.project._provider", return_value=monitor) as provider:
        assert main(args) == 0
        assert not (data_root() / "trust").exists()
        assert main(["trust", "."]) == 0
        assert main(args) == 0
        assert not monitor._running
        assert main(["trust", "revoke", "."]) == 0
        assert main(args) == 0
        provider.assert_called_once_with(project, "Cargo.toml")
    assert launches == [False, True, False]
    assert project_workspace(project) is None


def test_saved_java_sources_are_bounded_and_revocable(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from synapse.core.trust import saved_jvm

    java = project.parent / "jdk/bin/java"
    java.parent.mkdir(parents=True)
    java.touch(mode=0o700)
    monkeypatch.setenv("JAVA_HOME", str(java.parent.parent))
    helper = data_root() / "backends/java/SynapseJavac.class"
    helper.parent.mkdir(parents=True)
    helper.write_bytes(b"first")
    src = project / "src"
    src.mkdir()
    (src / "A.java").touch()
    select = ["backend", "select", "java", "src"]
    assert main(select) == 2
    assert main(["trust", "."]) == 0
    with patch("synapse.core.semantics.java.JavacCalls.version", return_value="25"):
        assert main(select) == 0
        (src / "B.java").touch()
        assert main(["backend", "select", "status"]) == 0
        text = capsys.readouterr().out
        assert "src/A.java" in text and "src/B.java" not in text
        assert project_workspace(project) is not None
        assert main(["backend", "select", "java", "../outside.java"]) == 2
        assert project_workspace(project) is not None
        (src / "A.java").unlink()
        assert project_workspace(project) is None
        (src / "A.java").touch()
        helper.write_bytes(b"changed")
        assert project_workspace(project) is None
        assert main(["backend", "select", "clear"]) == 0
        assert saved_jvm(project) is None and is_trusted(project)
        assert main(select) == 0
        assert main(["trust", "revoke", "."]) == 0
        assert main(["trust", "."]) == 0
        assert saved_jvm(project) is None


def test_select_kotlin_freezes_only_kt_files(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.core.trust import saved_jvm

    assert main(["trust", "."]) == 0
    src = project / "src"
    src.mkdir()
    (src / "Example.kt").touch()
    (src / "Other.java").touch()
    plugin = data_root() / "backends/kotlin/synapse-kotlin.jar"
    plugin.parent.mkdir(parents=True)
    plugin.write_bytes(b"plugin")
    monkeypatch.setattr("synapse.cli.main.find_java_executable", lambda root: Path("/jdk/bin/java"))
    monkeypatch.setattr("synapse.cli.main.kotlin_home", lambda: Path("/kotlinc"))
    with patch("synapse.core.watch.project.kotlin_workspace") as monitor:
        assert main(["backend", "select", "kotlin", "src"]) == 0
        selection = saved_jvm(project)
        assert selection and selection[4:] == ("src/Example.kt",)
        assert project_workspace(project) is monitor.return_value
        assert monitor.call_args.kwargs["plugin_sha256"] == selection[3]
        (src / "alias.kt").symlink_to(src / "Example.kt")
        assert main(["backend", "select", "kotlin", "src"]) == 2
        assert saved_jvm(project) == selection


def test_damaged_jvm_selection_cannot_block_revoke(project: Path) -> None:
    assert main(["trust", "."]) == 0
    (grant,) = (data_root() / "trust").iterdir()
    grant.with_name("jvm-" + grant.name).mkdir()
    assert main(["trust", "revoke", "."]) == 0
    assert not is_trusted(project)
