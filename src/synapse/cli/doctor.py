"""Doctor checks for validating a Synapse installation through MCP."""

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryFile

import anyio
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.types import CallToolResult, TextContent

from synapse.cli.adapters import (
    AgentAdapter,
    get_adapter,
    instruction_status,
    resolve_global_instruction_path,
    resolve_instruction_path,
)
from synapse.cli.installer import config_has_mcp_server, resolve_config_path
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.lifecycle import repair_running_watch
from synapse.core.trust import SESSION_GRANT, is_trusted
from synapse.core.watch import (
    SHARED_WATCH_CONFLICT,
    current_writer_provenance,
    project_manifest_family,
    project_manifests,
    watch_status_payload,
)
from synapse.core.workspace import db_path, normalize_workspace_path
from synapse.mcp.instructions import SERVER_INSTRUCTIONS, VERIFIED_PATH_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile, tool_names_for_profile


def expected_tools(profile: ToolProfile) -> set[str]:
    """Expected advertised tool names, derived from the single profile registry."""
    return set(tool_names_for_profile(profile))


@dataclass(frozen=True, slots=True)
class DoctorCheck:
    """One doctor check result."""

    name: str
    status: str
    message: str


@dataclass(frozen=True, slots=True)
class DoctorReport:
    """Complete doctor report."""

    workspace_path: str
    agent: str | None
    checks: list[DoctorCheck]


def _check_orientation(result: CallToolResult) -> DoctorCheck:
    if result.isError:
        return DoctorCheck("mcp_call", "fail", "synapse_orient returned a tool error")
    if len(result.content) != 1 or not isinstance(result.content[0], TextContent):
        return DoctorCheck("mcp_call", "fail", "expected one synapse_orient text result")
    text = result.content[0].text
    try:
        page = json.loads(text)
    except ValueError:
        return DoctorCheck("mcp_call", "fail", "synapse_orient returned invalid JSON")
    if not (
        isinstance(page, dict)
        and isinstance(page.get("payload_complete"), bool)
        and isinstance(page.get("coverage"), dict)
        and page["coverage"].get("scope") == "ranked-orientation"
        and isinstance(page.get("matches"), list)
        and isinstance(page.get("files"), list)
    ):
        return DoctorCheck("mcp_call", "fail", "invalid synapse_orient response")
    return DoctorCheck("mcp_call", "ok", f"orientation returned {len(text)} chars")


async def _probe_mcp(
    workspace_root: Path, profile: ToolProfile = ToolProfile.DEFAULT
) -> tuple[list[str], DoctorCheck, str | None]:
    env = dict(os.environ, _SYNAPSE_PROBE="1")
    env.pop("PYTHONPATH", None)
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-P",
            "-m",
            "synapse",
            "serve",
            "--workspace",
            str(workspace_root),
            "--profile",
            profile.value,
        ],
        env=env,
    )
    with TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errors:
        try:
            with anyio.fail_after(20):
                async with (
                    stdio_client(params, errlog=errors) as (read_stream, write_stream),
                    ClientSession(read_stream, write_stream) as session,
                ):
                    initialized = await session.initialize()
                    instructions = getattr(initialized, "instructions", None)
                    tools_response = await session.list_tools()
                    tool_names = sorted(tool.name for tool in tools_response.tools)
                    result = await session.call_tool(
                        "synapse_orient",
                        {"terms": []},
                    )
        except Exception as exc:
            # The child can exit before the MCP handshake. Only surface the known diagnostic.
            errors.seek(0)
            if f"error: {SHARED_WATCH_CONFLICT}" in errors.read(4096).splitlines():
                raise RuntimeError(SHARED_WATCH_CONFLICT) from exc
            raise
    return tool_names, _check_orientation(result), instructions


def _check_package() -> DoctorCheck:
    try:
        runtime = current_writer_provenance()
        return DoctorCheck(
            "package",
            "ok",
            f"Synapse {runtime.package_version} from {runtime.package_location} "
            f"(writer contract {runtime.contract_version})",
        )
    except Exception as exc:  # pragma: no cover - defensive startup check
        return DoctorCheck("package", "fail", f"package import failed: {exc}")


def _check_agent(agent: str) -> tuple[AgentAdapter | None, DoctorCheck]:
    try:
        adapter = get_adapter(agent)
    except ValueError as exc:
        return None, DoctorCheck("agent", "fail", str(exc))
    return adapter, DoctorCheck("agent", "ok", f"{adapter.display_name} adapter found")


def _check_workspace(workspace_root: Path) -> DoctorCheck:
    if not workspace_root.exists() or not workspace_root.is_dir():
        return DoctorCheck("workspace", "fail", f"{workspace_root} is not a directory")
    return DoctorCheck("workspace", "ok", str(workspace_root))


def _check_mcp_config(
    agent: str,
    adapter: AgentAdapter,
    workspace_root: Path,
    scope: str | None,
) -> DoctorCheck:
    resolved_scope = scope or adapter.default_scope
    try:
        config_path = resolve_config_path(adapter, workspace_root, resolved_scope)
        if config_has_mcp_server(agent, workspace_root, scope=resolved_scope):
            return DoctorCheck("mcp_config", "ok", f"synapse entry found in {config_path}")
        return DoctorCheck("mcp_config", "warn", f"synapse entry not found in {config_path}")
    except ValueError as exc:
        return DoctorCheck("mcp_config", "warn", str(exc))


def _check_instructions(
    agent: str,
    workspace_root: Path,
    *,
    scope: str | None = None,
    project_path: Path | None = None,
) -> DoctorCheck:
    adapter = get_adapter(agent)
    user = scope == "user" and project_path is None
    label = "Global" if user else "Project"
    target = adapter.global_instructions if user else adapter.project_instructions
    if target is None:
        return DoctorCheck("instructions", "ok", f"{label} instructions unsupported")
    try:
        path = (
            resolve_global_instruction_path(agent)
            if user
            else project_path or resolve_instruction_path(agent, workspace_root)
        )
        status = instruction_status(path, target)
    except (OSError, UnicodeError) as exc:
        return DoctorCheck("instructions", "warn", str(exc))
    return DoctorCheck(
        "instructions",
        "ok" if status == "current" else "warn",
        f"{label} instructions {status} at {path}",
    )


def _check_index(workspace_root: Path) -> DoctorCheck:
    try:
        repair = repair_running_watch(workspace_root)
        if repair is not None:
            return DoctorCheck("index", "ok", repair)
        stats = index_workspace(workspace_root)
    except Exception as exc:
        return DoctorCheck("index", "fail", f"indexing failed: {exc}")
    return DoctorCheck(
        "index",
        "ok",
        (
            f"indexed={stats.indexed_files}, skipped={stats.skipped_files}, "
            f"removed={stats.removed_files}"
        ),
    )


def _check_indexed_files(workspace_root: Path) -> DoctorCheck:
    indexed_files = len(SymbolIndex(db_path(workspace_root)).list_indexed_files())
    if indexed_files == 0:
        return DoctorCheck("indexed_files", "warn", "no supported source files indexed")
    return DoctorCheck("indexed_files", "ok", f"{indexed_files} files indexed")


def _check_watch(workspace_root: Path) -> DoctorCheck:
    watch_status = watch_status_payload(workspace_root)
    if watch_status["running"] and not watch_status["degraded"]:
        contract = watch_status["writer_contract_version"]
        if not watch_status["writer_contract_current"]:
            return DoctorCheck(
                "watch",
                "fail",
                f"daemon writer contract {contract or 'unknown'} "
                f"(expected {watch_status['writer_contract_expected']})",
            )
        return DoctorCheck(
            "watch",
            "ok",
            f"daemon running via {watch_status['backend']} "
            f"(Synapse {watch_status['writer_package_version'] or 'unknown'}, "
            f"writer contract {contract})",
        )
    return DoctorCheck(
        "watch",
        "fail",
        "watch daemon is not healthy; Synapse cannot guarantee a fresh index",
    )


def _structural_hint(root: Path) -> str:
    """Explain the fresh probe without starting another analyzer."""
    if not is_trusted(root):
        if SESSION_GRANT in os.environ:
            return (
                "SYNAPSE_TRUSTED_WORKSPACE does not match this canonical root. "
                "Review the session grant before restarting the client."
            )
        return (
            "Structural navigation is the default. Only for a trusted project, "
            "run synapse trust . from the workspace root and restart the client."
        )
    try:
        candidates = project_manifests(root)
        if not candidates:
            return "No supported project manifest at the workspace root."
        if len(candidates) > 1:
            return "Multiple manifests. Doctor starts a separate server without --approve-manifest."
        if candidates[0].is_symlink():
            return "The root manifest is a symlink and cannot select an analyzer."
        if candidates[0].name == "go.work":
            return "Go workspaces require --approve-manifest go.work and an updated Go helper."
    except OSError:
        return "Could not check the root manifests."
    family = project_manifest_family(candidates[0].name)
    return (
        f"No analyzer selected. Run synapse backend list {family} --workspace . "
        "from the workspace root to check prerequisites."
    )


def _check_mcp_probe(workspace_root: Path) -> list[DoctorCheck]:
    try:
        tool_names, call_check, instructions = anyio.run(_probe_mcp, workspace_root)
    except Exception as exc:
        return [DoctorCheck("mcp", "fail", f"MCP probe failed: {exc}")]
    checks: list[DoctorCheck] = []
    expected = expected_tools(ToolProfile.DEFAULT)
    advertised = set(tool_names)
    missing_tools = sorted(expected - advertised)
    unexpected_tools = sorted(advertised - expected)
    if missing_tools:
        checks.append(
            DoctorCheck("mcp_tools", "fail", f"missing tools: {', '.join(missing_tools)}")
        )
    elif unexpected_tools:
        checks.append(
            DoctorCheck(
                "mcp_tools",
                "fail",
                f"unexpected tools in default profile: {', '.join(unexpected_tools)}",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "mcp_tools",
                "ok",
                f"{len(tool_names)} tools advertised by a fresh MCP server. "
                "Restart existing clients after upgrades to refresh cached tools.",
            )
        )
    if instructions:
        message = "server instructions advertised"
        if not missing_tools and instructions.startswith(SERVER_INSTRUCTIONS):
            if instructions.startswith(VERIFIED_PATH_INSTRUCTIONS):
                message = (
                    "Fresh server advertises structural navigation and verified call paths. "
                    "No path tested."
                )
            else:
                message = "Fresh server advertises structural navigation."
                checks.append(
                    DoctorCheck("path_verification", "ok", _structural_hint(workspace_root))
                )
        checks.append(DoctorCheck("server_instructions", "ok", message))
    else:
        checks.append(DoctorCheck("server_instructions", "warn", "server instructions missing"))
    checks.append(call_check)
    return checks


def run_doctor(
    path: str | Path = ".",
    agent: str | None = None,
    *,
    scope: str | None = None,
    project_instruction_path: Path | None = None,
    skip_instructions: bool = False,
) -> DoctorReport:
    """Check scoped agent files or the project instructions selected by setup."""
    checks: list[DoctorCheck] = []
    workspace_root = normalize_workspace_path(path)

    package_check = _check_package()
    checks.append(package_check)
    if package_check.status == "fail":
        return DoctorReport(str(workspace_root), agent, checks)

    adapter = None
    if agent is not None:
        adapter, agent_check = _check_agent(agent)
        checks.append(agent_check)

    workspace_check = _check_workspace(workspace_root)
    checks.append(workspace_check)
    if workspace_check.status == "fail":
        return DoctorReport(str(workspace_root), agent, checks)

    if agent is not None and adapter is not None:
        checks.append(_check_mcp_config(agent, adapter, workspace_root, scope))
        if not skip_instructions:
            checks.append(
                _check_instructions(
                    agent, workspace_root, scope=scope, project_path=project_instruction_path
                )
            )

    index_check = _check_index(workspace_root)
    checks.append(index_check)
    if index_check.status == "fail":
        return DoctorReport(str(workspace_root), agent, checks)

    checks.append(_check_indexed_files(workspace_root))
    checks.extend(_check_mcp_probe(workspace_root))
    checks.append(_check_watch(workspace_root))
    return DoctorReport(str(workspace_root), agent, checks)


def has_failures(report: DoctorReport) -> bool:
    """Return whether the report contains a hard failure."""
    return any(check.status == "fail" for check in report.checks)


def report_to_json(report: DoctorReport) -> str:
    """Return a JSON representation of a doctor report."""
    return json.dumps(asdict(report), indent=2) + "\n"


def format_report(report: DoctorReport) -> str:
    """Return a human-readable doctor report."""
    lines = ["Synapse doctor", "", f"Workspace: {report.workspace_path}"]
    if report.agent is not None:
        lines.append(f"Agent: {report.agent}")
    lines.append("")
    for check in report.checks:
        lines.append(f"[{check.status}] {check.name}: {check.message}")
    return "\n".join(lines) + "\n"
