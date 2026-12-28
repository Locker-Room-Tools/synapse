"""Tests for MCP server metadata."""

from pathlib import Path
from threading import Event
from types import SimpleNamespace

import anyio
import pytest
from mcp.server.fastmcp import FastMCP
from packaging.version import Version

from synapse.core.cache import CachePolicy
from synapse.mcp import server
from synapse.mcp.server import mcp


def test_server_instructions_advertise_synapse_first_flow() -> None:
    """The MCP handshake carries agent-facing Synapse-first instructions."""
    instructions = mcp.instructions

    assert instructions is not None
    assert "synapse_orient" in instructions
    assert "synapse_inspect" in instructions
    assert "repository vocabulary" in instructions
    assert "never proof of absence" in instructions
    assert "initialize the workspace automatically" in instructions.lower()


def test_server_instructions_carry_the_orchestration_contract() -> None:
    """The handshake states facet planning, small selection, gap closure, and stopping."""
    instructions = " ".join((mcp.instructions or "").split())

    assert "evidence facets" in instructions
    assert "4-8 discriminative terms" in instructions
    assert "2-3 initial facet-diverse anchors" in instructions
    assert "1-2 returned relation handles" in instructions
    assert "no budget parameter to raise" in instructions
    assert "verified, partial, or missing" in instructions
    assert "one bounded close attempt" in instructions
    assert "verified or unresolved" in instructions
    assert "broad repository search" in instructions
    assert "requested deliverables" in instructions
    assert "guard or recovery path" in instructions


def test_plugin_cache_is_never_the_default_project(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from synapse.mcp.workspace import current_workspace

    monkeypatch.setenv("_SYNAPSE_PLUGIN_CWD", "1")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(server, "configure_workspace", lambda path: pytest.fail("used cache"))
    with pytest.raises(ValueError, match="absolute project root"):
        current_workspace()

    def check_stdio(instance: FastMCP, *, transport: str) -> None:
        assert transport == "stdio"
        assert "workspace_path" in (instance.instructions or "")

    monkeypatch.setattr(FastMCP, "run", check_stdio)
    server.run()


@pytest.mark.parametrize("plugin", [False, True])
def test_noncanonical_grant_never_probes_or_advertises_definitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plugin: bool
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", f"{root}/.")
    monkeypatch.setenv("_SYNAPSE_PLUGIN_CWD", "1")
    monkeypatch.setattr(
        "synapse.mcp.workspace.project_workspace", lambda root: pytest.fail("probe")
    )

    def check_stdio(instance: FastMCP, *, transport: str) -> None:
        assert "mode=definition" not in (instance.instructions or "")
        tools = {tool.name: tool for tool in anyio.run(instance.list_tools)}
        mode = tools["synapse_inspect"].inputSchema["properties"]["mode"]
        assert "definition" not in mode["enum"]

    monkeypatch.setattr(FastMCP, "run", check_stdio)
    server.run(None if plugin else root)


def test_server_rejects_a_missing_workspace_before_starting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Serving never creates cache state for a nonexistent workspace."""
    data_root = tmp_path / "data-root"
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(data_root))
    monkeypatch.setattr(server.mcp, "run", lambda **_: pytest.fail("server started"))

    with pytest.raises(NotADirectoryError, match="Workspace is not a directory"):
        server.run(tmp_path / "missing")

    assert not data_root.exists()


def test_server_starts_stdio_without_initializing_new_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A new workspace exposes ensure/status tools without eager initialization."""
    calls: list[object] = []
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    def fake_configure(path: Path) -> Path:
        calls.append(("configure", path))
        return workspace

    def fake_run(*, transport: str) -> None:
        calls.append(("stdio", transport))

    monkeypatch.setattr(server, "configure_workspace", fake_configure)
    monkeypatch.setattr(server, "read_metadata", lambda path: None)
    monkeypatch.setattr(
        server,
        "ensure_watch_daemon",
        lambda path: pytest.fail("started daemon for new workspace"),
    )
    monkeypatch.setattr(server.mcp, "run", fake_run)

    server.run(workspace)

    assert calls == [
        ("configure", workspace),
        ("stdio", "stdio"),
    ]


def test_server_daemon_failure_prevents_stdio_for_initialized_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An initialized workspace retains the strict daemon freshness invariant."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(server, "configure_workspace", lambda path: workspace)
    monkeypatch.setattr(server, "read_metadata", lambda path: object())

    monkeypatch.setattr(server, "db_file_path", lambda path: Path(__file__))

    def fail_ensure(path: Path) -> None:
        raise RuntimeError("daemon unavailable")

    monkeypatch.setattr(server, "ensure_watch_daemon", fail_ensure)
    monkeypatch.setattr(server.mcp, "run", lambda **_: pytest.fail("server started"))

    with pytest.raises(RuntimeError, match="daemon unavailable"):
        server.run(workspace)


def test_server_auto_detects_workspace_when_global_config_has_no_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Portable global config delegates cwd repository discovery to workspace context."""
    calls: list[object] = []
    workspace = tmp_path / "repository"
    workspace.mkdir()

    def fake_configure(path: Path | None) -> Path:
        calls.append(("configure", path))
        return workspace

    monkeypatch.setattr(server, "configure_workspace", fake_configure)
    monkeypatch.setattr(server, "read_metadata", lambda path: None)
    monkeypatch.setattr(server.mcp, "run", lambda *, transport: calls.append(("run", transport)))

    server.run()

    assert calls == [("configure", None), ("run", "stdio")]


@pytest.mark.parametrize("pruned", [False, True])
def test_connecting_alone_does_not_restore_idle_or_pruned_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pruned: bool,
) -> None:
    monkeypatch.setattr(server, "read_metadata", lambda path: object())
    monkeypatch.setattr(
        server, "db_file_path", lambda path: tmp_path / "gone" if pruned else Path(__file__)
    )
    monkeypatch.setattr(
        server,
        "read_watch_status",
        lambda path: SimpleNamespace(running=False, needs_reconcile=not pruned),
    )
    monkeypatch.setattr(server, "ensure_watch_daemon", lambda path: pytest.fail("resumed"))
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: None)
    server.run(tmp_path)


def test_daily_collection_runs_off_stdio_and_skips_doctor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = Event()
    monkeypatch.setattr(server, "cache_policy", lambda: CachePolicy(enabled=True))
    monkeypatch.setattr(server, "collect_cache", lambda root: called.set())
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: None)
    monkeypatch.setenv("_SYNAPSE_PROBE", "1")
    server.run(tmp_path)
    assert not called.is_set()
    monkeypatch.delenv("_SYNAPSE_PROBE")
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: called.wait(5))
    server.run(tmp_path)
    assert called.is_set()


def test_update_reminder_is_limited_to_one_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    instructions = []

    def capture(self: FastMCP, *, transport: str) -> None:
        instructions.append(self.instructions or "")

    monkeypatch.setattr(FastMCP, "run", capture)
    server.run(tmp_path, available_update=Version("1.2"))
    server.run(tmp_path)
    assert "synapse update --skip 1.2" in instructions[0]
    assert "synapse update" not in instructions[1]


def test_approved_pair_without_helpers_reports_both_scopes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path.resolve() / "project"
    root.mkdir()
    (root / "go.mod").touch()
    (root / "tsconfig.json").touch()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    monkeypatch.setenv("_SYNAPSE_PROBE", "1")
    monkeypatch.setattr(FastMCP, "run", lambda *args, **kwargs: None)
    server.run(root, approved_manifests=("go.mod", "tsconfig.json"))
    output = capsys.readouterr()
    assert "Verified paths unavailable for go, javascript, tsx, typescript" in output.err
    assert not output.out
