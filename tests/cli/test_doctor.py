"""Doctor reporting and probe isolation."""

import json
import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from synapse import __version__
from synapse.cli import doctor
from synapse.cli.adapters import global_snippet, install_global_instruction, project_snippet
from synapse.cli.doctor import (
    DoctorReport,
    expected_tools,
    format_report,
    has_failures,
    report_to_json,
    run_doctor,
)
from synapse.core import lifecycle
from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION, SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.watch import WatchStatus, wait_for_watch_to_stop, watch_status_payload
from synapse.core.watch.state import default_watch_status, write_watch_status
from synapse.core.watch.supervisor import WatchLock, request_watch_stop
from synapse.core.workspace import db_path
from synapse.mcp.instructions import SERVER_INSTRUCTIONS, VERIFIED_PATH_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile

_VERIFIED_MESSAGE = (
    "Fresh server advertises structural navigation and verified call paths. No path tested."
)


def _check_status(report: DoctorReport, name: str) -> str:
    return next(check.status for check in report.checks if check.name == name)


def _stub_probe(
    monkeypatch: pytest.MonkeyPatch,
    *,
    tools: set[str] | None = None,
    instructions: str | None = "use synapse tools",
    error: Exception | None = None,
) -> None:
    async def fake_probe(
        _workspace_root: Path, _profile: ToolProfile = ToolProfile.DEFAULT
    ) -> tuple[list[str], doctor.DoctorCheck, str | None]:
        if error is not None:
            raise error
        advertised = tools if tools is not None else expected_tools(ToolProfile.DEFAULT)
        return (
            sorted(advertised),
            doctor.DoctorCheck("mcp_call", "ok", "orientation returned"),
            instructions,
        )

    monkeypatch.setattr(doctor, "_probe_mcp", fake_probe)
    monkeypatch.setattr(
        doctor,
        "watch_status_payload",
        lambda path: {
            "running": True,
            "degraded": False,
            "backend": "polling",
            "writer_contract_version": INDEX_WRITER_CONTRACT_VERSION,
            "writer_contract_current": True,
            "writer_package_version": __version__,
        },
    )


def test_doctor_replaces_older_writer_before_rebuilding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    source = root / "app.py"
    source.write_text("def old(): pass\n", encoding="utf-8")
    index_workspace(root)
    source.write_text("def updated(): pass\n", encoding="utf-8")
    old = replace(
        default_watch_status(root),
        running=True,
        backend="polling",
        pid=os.getpid(),
        writer_contract_version=15,
    )
    write_watch_status(root, old)
    lock = WatchLock(root)
    lock.acquire()

    def stop(path: Path, *, expected_pid: int, expected_session: str | None) -> None:
        assert expected_session is None
        assert expected_pid == old.pid
        lock.release()
        write_watch_status(path, replace(old, running=False))

    def restart(path: Path) -> WatchStatus:
        current = replace(
            old,
            writer_contract_version=INDEX_WRITER_CONTRACT_VERSION,
            writer_package_version=__version__,
        )
        write_watch_status(path, current)
        return current

    _stub_probe(monkeypatch)
    monkeypatch.setattr(doctor, "watch_status_payload", watch_status_payload)
    monkeypatch.setattr(lifecycle, "request_watch_stop", stop)
    monkeypatch.setattr(lifecycle, "ensure_watch_daemon", restart)
    try:
        report = run_doctor(root)
    finally:
        lock.release()

    assert not has_failures(report), format_report(report)
    assert SymbolIndex(db_path(root)).search_symbols("updated")
    checks = {check.name: check.message for check in report.checks}
    assert "previous writer contract 15" in checks["index"]
    assert f"writer contract {INDEX_WRITER_CONTRACT_VERSION}" in checks["watch"]
    assert "fresh MCP server" in checks["mcp_tools"]
    assert "cached tools" in checks["mcp_tools"]


def test_doctor_refuses_a_newer_writer_without_stopping_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    index_workspace(root)
    newer = INDEX_WRITER_CONTRACT_VERSION + 1
    write_watch_status(
        root,
        replace(
            default_watch_status(root),
            running=True,
            pid=os.getpid(),
            writer_contract_version=newer,
        ),
    )
    monkeypatch.setattr(
        lifecycle,
        "request_watch_stop",
        lambda *_args, **_kwargs: pytest.fail("stopped newer writer"),
    )

    report = run_doctor(root)

    assert _check_status(report, "index") == "fail"
    assert f"newer writer contract {newer}" in format_report(report)


def test_doctor_fails_fast_on_missing_workspace(tmp_path: Path) -> None:
    """A nonexistent workspace is a hard failure and stops further checks."""
    report = run_doctor(tmp_path / "missing")

    assert _check_status(report, "workspace") == "fail"
    assert has_failures(report)
    assert not any(check.name == "index" for check in report.checks)


def test_doctor_flags_unknown_agent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unsupported agent id produces an agent failure check."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    _stub_probe(monkeypatch)
    (tmp_path / "app.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")

    report = run_doctor(tmp_path, agent="unknown-agent")

    assert _check_status(report, "agent") == "fail"
    assert has_failures(report)


@pytest.mark.parametrize(
    ("text", "state"),
    [
        (None, "absent"),
        ("# Personal notes\n\n" + global_snippet(), "current"),
        (project_snippet("codex"), "stale"),
        (global_snippet().replace("synapse_orient", "my_orient"), "modified"),
    ],
)
def test_user_scope_checks_codex_home_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str | None, state: str
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / "AGENTS.md").write_text(project_snippet("codex"), encoding="utf-8")
    home = tmp_path / "custom"
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    _stub_probe(monkeypatch)
    path = home / "AGENTS.md"
    if text is not None:
        home.mkdir()
        path.write_bytes(text.encode())

    report = run_doctor(root, agent="codex", scope="user")
    check = next(c for c in report.checks if c.name == "instructions")
    assert check.status == ("ok" if state == "current" else "warn")
    assert check.message == f"Global instructions {state} at {path}"
    assert (path.read_bytes() if path.exists() else None) == (
        text.encode() if text is not None else None
    )


def test_setup_checks_only_the_requested_project_instructions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "home"))
    _stub_probe(monkeypatch)
    guide = tmp_path / "GUIDE.md"
    guide.write_text(project_snippet("codex"), encoding="utf-8")

    report = run_doctor(tmp_path, "codex", scope="user", project_instruction_path=guide)
    check = next(c for c in report.checks if c.name == "instructions")
    assert check.status == "ok" and check.message == f"Project instructions current at {guide}"

    skipped = run_doctor(tmp_path, "codex", scope="user", skip_instructions=True)
    assert "instructions" not in {c.name for c in skipped.checks}
    assert _check_status(skipped, "mcp_config") == "warn"


def test_global_instruction_check_respects_owned_files_and_unsupported_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KIRO_HOME", str(tmp_path / "kiro"))
    path = install_global_instruction("kiro").path
    assert doctor._check_instructions("kiro", tmp_path, scope="user").status == "ok"
    edited = path.read_bytes().replace(b"inclusion: always", b"inclusion: manual")
    path.write_bytes(edited)
    check = doctor._check_instructions("kiro", tmp_path, scope="user")
    assert check.status == "warn" and "modified" in check.message
    assert path.read_bytes() == edited
    unsupported = doctor._check_instructions("cursor", tmp_path, scope="user")
    assert unsupported.status == "ok" and unsupported.message == "Global instructions unsupported"


def test_doctor_missing_agent_setup_warns_but_healthy_daemon_passes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing optional agent files warn while a healthy daemon keeps doctor successful."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    _stub_probe(monkeypatch)
    (tmp_path / "app.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")

    report = run_doctor(tmp_path, agent="claude-code", scope="project")

    assert _check_status(report, "agent") == "ok"
    assert _check_status(report, "mcp_config") == "warn"
    assert _check_status(report, "instructions") == "warn"
    assert _check_status(report, "index") == "ok"
    assert not has_failures(report)


@pytest.mark.parametrize(
    ("running", "degraded"),
    [(False, False), (True, True)],
)
def test_doctor_unhealthy_watch_is_a_hard_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    running: bool,
    degraded: bool,
) -> None:
    """Doctor fails when freshness cannot be guaranteed by a healthy daemon."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    _stub_probe(monkeypatch)
    monkeypatch.setattr(
        doctor,
        "watch_status_payload",
        lambda path: {
            "running": running,
            "degraded": degraded,
            "backend": "polling",
        },
    )
    (tmp_path / "app.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")

    report = run_doctor(tmp_path)

    assert _check_status(report, "watch") == "fail"
    assert has_failures(report)


@pytest.mark.parametrize(
    ("instructions", "message"),
    [
        (SERVER_INSTRUCTIONS, "Fresh server advertises structural navigation."),
        (
            SERVER_INSTRUCTIONS + "\n\nUpdate available.",
            "Fresh server advertises structural navigation.",
        ),
        (VERIFIED_PATH_INSTRUCTIONS, _VERIFIED_MESSAGE),
        (VERIFIED_PATH_INSTRUCTIONS + "\n\nUpdate available.", _VERIFIED_MESSAGE),
        ("No verified-backend-calls available", "server instructions advertised"),
    ],
    ids=["structural", "structural-notice", "verified", "verified-notice", "unknown"],
)
def test_doctor_reports_advertised_navigation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, instructions: str, message: str
) -> None:
    _stub_probe(monkeypatch, instructions=instructions)
    report = DoctorReport(str(tmp_path), None, doctor._check_mcp_probe(tmp_path))
    checks = json.loads(report_to_json(report))["checks"]
    assert {"name": "server_instructions", "status": "ok", "message": message} in checks
    assert f"[ok] server_instructions: {message}" in format_report(report)
    assert any(c["name"] == "path_verification" for c in checks) == (
        message == "Fresh server advertises structural navigation."
    )
    assert not has_failures(report)


def test_doctor_does_not_advertise_navigation_with_missing_inspect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_probe(monkeypatch, tools={"synapse_orient"}, instructions=VERIFIED_PATH_INSTRUCTIONS)
    report = DoctorReport(str(tmp_path), None, doctor._check_mcp_probe(tmp_path))
    assert has_failures(report)
    assert "verified call paths" not in format_report(report)


def test_doctor_fails_when_tools_are_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A server that omits expected tools is reported as a hard failure."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    _stub_probe(
        monkeypatch,
        tools=set(sorted(expected_tools(ToolProfile.DEFAULT))[:1]),
        instructions=None,
    )
    (tmp_path / "app.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")

    report = run_doctor(tmp_path)

    assert _check_status(report, "mcp_tools") == "fail"
    assert _check_status(report, "server_instructions") == "warn"
    assert has_failures(report)


def test_doctor_reports_probe_crash_as_mcp_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crashing MCP probe becomes a structured mcp failure check."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    _stub_probe(monkeypatch, error=RuntimeError("server exploded"))
    (tmp_path / "app.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")

    report = run_doctor(tmp_path)

    assert _check_status(report, "mcp") == "fail"
    assert "server exploded" in next(c.message for c in report.checks if c.name == "mcp")


def test_doctor_report_serialization_round_trip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reports render as JSON and human-readable text with every check present."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    _stub_probe(monkeypatch)
    (tmp_path / "app.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")

    report = run_doctor(tmp_path)

    json_text = report_to_json(report)
    human_text = format_report(report)
    for check in report.checks:
        assert check.name in json_text
        assert check.name in human_text
    assert not has_failures(report)


@pytest.mark.parametrize(
    ("grant", "files", "hint"),
    [
        ("none", ("go.mod",), "synapse trust ."),
        ("saved", ("go.mod",), "synapse backend list go --workspace ."),
        ("empty", ("go.mod",), "Review the session grant"),
        ("other", ("go.mod",), "does not match"),
        ("root", (), "No supported project manifest"),
        ("root", ("go.mod", "tsconfig.json"), "separate server without --approve-manifest"),
        ("root", ("go.mod",), "No analyzer selected"),
        ("root", ("go.work",), "--approve-manifest go.work"),
        ("root", ("tsconfig.json",), "synapse backend list typescript --workspace ."),
    ],
)
def test_structural_probe_explains_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, grant: str, files: tuple[str, ...], hint: str
) -> None:
    _stub_probe(monkeypatch, instructions=SERVER_INSTRUCTIONS)
    for name in files:
        (tmp_path / name).touch()
    monkeypatch.setattr(
        "synapse.core.trust.persistent_trust", lambda path: grant in ("saved", "empty")
    )
    if grant in ("none", "saved"):
        monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    elif grant == "empty":
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", "")
    else:
        root = tmp_path if grant == "root" else tmp_path.parent
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    if grant not in ("root", "saved"):
        monkeypatch.setattr(doctor, "project_manifests", lambda _: pytest.fail("untrusted scan"))
    report = DoctorReport(str(tmp_path), None, doctor._check_mcp_probe(tmp_path))
    assert hint in format_report(report)
    assert hint in next(
        c["message"]
        for c in json.loads(report_to_json(report))["checks"]
        if c["name"] == "path_verification"
    )
    assert not has_failures(report)


@pytest.mark.skipif(os.name == "nt", reason="Requires symlinks")
def test_structural_hint_rejects_linked_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(tmp_path))
    (tmp_path / "target").touch()
    (tmp_path / "go.mod").symlink_to(tmp_path / "target")
    assert "symlink" in doctor._structural_hint(tmp_path)


def test_probe_ignores_workspace_python_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYNAPSE_SHARED_WATCH", "0")
    monkeypatch.setenv("PYTHONPATH", ".")
    (tmp_path / "synapse.py").write_text("raise RuntimeError('workspace module imported')\n")
    try:
        checks = doctor._check_mcp_probe(tmp_path)
        assert any(c.name == "mcp_call" and c.status == "ok" for c in checks), checks
    finally:
        request_watch_stop(tmp_path)
        assert wait_for_watch_to_stop(tmp_path)


@pytest.mark.parametrize(
    ("error", "text"),
    [(True, "private error detail"), (False, "not json"), (False, "{}")],
)
def test_doctor_rejects_nonempty_failed_orientation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: bool, text: str
) -> None:
    from mcp.client.session import ClientSession
    from mcp.types import CallToolResult, TextContent

    async def failed_call(*args: object, **kwargs: object) -> CallToolResult:
        return CallToolResult(isError=error, content=[TextContent(type="text", text=text)])

    monkeypatch.setattr(ClientSession, "call_tool", failed_call)
    report = DoctorReport(str(tmp_path), None, doctor._check_mcp_probe(tmp_path))
    assert _check_status(report, "mcp_tools") == "ok"
    assert _check_status(report, "mcp_call") == "fail"
    assert has_failures(report)
    assert text not in report_to_json(report)


def test_orientation_accepts_bounded_results_and_rejects_missing_content() -> None:
    from mcp.types import CallToolResult, TextContent

    page = {
        "files": [],
        "matches": [],
        "payload_complete": False,
        "coverage": {"scope": "ranked-orientation"},
    }
    block = TextContent(type="text", text=json.dumps(page))
    assert doctor._check_orientation(CallToolResult(content=[block])).status == "ok"
    assert doctor._check_orientation(CallToolResult(content=[block], isError=True)).status == "fail"
    assert doctor._check_orientation(CallToolResult(content=[])).status == "fail"


@pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="Shared watch host")
def test_doctor_explains_shared_host_conflict_without_stopping_other_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.core.watch import ensure_watch_daemon, watch_is_running

    monkeypatch.setenv("SYNAPSE_SHARED_WATCH", "1")
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "24")
    first, second = tmp_path / "first", tmp_path / "second"
    for root in (first, second):
        root.mkdir()
        (root / "app.py").write_text("def run(): pass\n")
    try:
        ensure_watch_daemon(first)
        monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "12")
        report = run_doctor(second)
        assert _check_status(report, "mcp") == "fail"
        assert "Shared watch version or settings differ" in report_to_json(report)
        assert "synapse watch stop --workspace PATH" in format_report(report)
        assert watch_is_running(first)
        monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "24")
        assert not has_failures(run_doctor(second))
    finally:
        for root in (first, second):
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)
