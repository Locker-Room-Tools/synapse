"""FastMCP server skeleton for Synapse."""

import os
import sys
from contextlib import ExitStack, nullcontext, suppress
from inspect import getdoc
from pathlib import Path
from threading import Event, Thread
from typing import Any
from weakref import WeakKeyDictionary

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.utilities.func_metadata import FuncMetadata
from packaging.version import Version

from synapse.core.cache import cache_policy, collect_cache
from synapse.core.navigation import definition_languages
from synapse.core.semantics import ClangPackage, DartPackage, LuaPackage, PhpPackage
from synapse.core.trust import is_trusted, workspace_argument
from synapse.core.watch import PathOwners, SemanticWorkspace
from synapse.core.watch.daemon import ensure_watch_daemon
from synapse.core.watch.state import read_watch_status
from synapse.core.watch.supervisor import WatchAlreadyRunning
from synapse.core.workspace import db_file_path, read_metadata
from synapse.mcp.instructions import SERVER_INSTRUCTIONS, VERIFIED_PATH_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile, specs_for_profile
from synapse.mcp.workspace import PluginWorkspace, configure_workspace, select_workspace

mcp = FastMCP("synapse", instructions=SERVER_INSTRUCTIONS)

# Keyed by the live server, never by id(): a dead server's entry must die with it,
# or a new server allocated at a recycled address inherits its registration state.
_registered: WeakKeyDictionary[
    FastMCP,
    tuple[
        set[str],
        SemanticWorkspace | PathOwners | PluginWorkspace | None,
        bool,
        tuple[Path, Path | ClangPackage | DartPackage | LuaPackage | PhpPackage] | None,
    ],
] = WeakKeyDictionary()


class _NavigationMetadata(FuncMetadata):
    def pre_parse_json(self, data: dict[str, Any]) -> dict[str, Any]:
        fields = self.arg_model.model_fields
        for key in data:
            if key not in fields:
                raise ValueError(f"Unknown argument {key!r}. Expected one of {', '.join(fields)}.")
        return super().pre_parse_json(data)


def register_tools(
    server: FastMCP,
    profile: ToolProfile,
    *,
    workspace: SemanticWorkspace | PathOwners | PluginWorkspace | None = None,
    inline_java: bool = False,
    swift: tuple[Path, Path] | None = None,
    dart: DartPackage | None = None,
    lua: LuaPackage | None = None,
    php: PhpPackage | None = None,
    clangd: ClangPackage | None = None,
) -> None:
    """Bind the caller's workspace on first registration. Its lifetime stays with the caller."""
    from synapse.mcp.tools import (
        DefinitionInspection,
        NavigationTools,
        synapse_inspect,
        synapse_orient,
    )

    if isinstance(workspace, SemanticWorkspace) and not workspace.path_languages:
        raise ValueError("A path provider requires a language")
    if sum(x is not None for x in (php, clangd, dart, lua, swift)) > 1:
        raise ValueError("Choose one saved definition provider")
    package = php or clangd or dart or lua
    requested = (package.snapshot.root, package) if package is not None else swift
    names, bound, enabled, saved = _registered.setdefault(
        server, (set(), workspace, inline_java, requested)
    )
    if requested is not None and requested != saved:
        raise ValueError("Configure saved definitions on first registration")
    if inline_java and not enabled:
        raise ValueError("Enable inline Java on first registration")
    if workspace is not None and workspace is not bound:
        raise ValueError("Cannot change a registered server's path provider")
    for spec in specs_for_profile(profile):
        if spec.func.__name__ not in names:
            func = spec.func
            description = getdoc(spec.func)
            if func is synapse_inspect and (bound is not None or saved is not None):
                navigation = NavigationTools(bound, inline_java=enabled)
                func = navigation.synapse_inspect
                if saved is not None and is_trusted(saved[0]):
                    func = DefinitionInspection(navigation, *saved).synapse_inspect
                    scope = (
                        "PHP static method calls"
                        if isinstance(saved[1], PhpPackage)
                        else "Swift package"
                    )
                    if isinstance(saved[1], DartPackage):
                        scope = "Dart prefixed calls in approved files"
                    if isinstance(saved[1], LuaPackage):
                        scope = "Lua dot calls in approved files"
                    if isinstance(saved[1], ClangPackage):
                        scope = f"Direct {saved[1].language} calls into approved headers"
                    description = f"{description}\n\n{getdoc(func)} {scope} only."
                elif isinstance(bound, PluginWorkspace) and bound.granted_roots:
                    func = DefinitionInspection(navigation, bound.granted_roots).synapse_inspect
                    description = (
                        f"{description}\n\n{getdoc(func)} Requires a supported path provider."
                    )
                elif (
                    isinstance(bound, (SemanticWorkspace, PathOwners))
                    and is_trusted(bound.root)
                    and (languages := definition_languages(bound))
                ):
                    func = DefinitionInspection(navigation, bound.root).synapse_inspect
                    scopes: dict[tuple[str, ...], str] = {
                        ("java",): "Fixed Java method calls",
                        ("kotlin",): "Top-level Kotlin calls",
                    }
                    scope = scopes.get(languages, f"Verified calls in {', '.join(languages)}")
                    description = f"{description}\n\n{getdoc(func)} {scope} only."
            elif func is synapse_orient and isinstance(workspace, PluginWorkspace):
                func = NavigationTools(workspace).synapse_orient
            # Normalize docstring indentation on Python versions before 3.13.
            # FastMCP skips input schema validation and its generated models ignore extra keys.
            tool = server._tool_manager.add_tool(
                func, description=description, structured_output=spec.structured_output
            )
            if spec.func in (synapse_orient, synapse_inspect):
                tool.parameters["additionalProperties"] = False
                tool.fn_metadata = _NavigationMetadata.model_validate(
                    tool.fn_metadata, from_attributes=True
                )
            names.add(spec.func.__name__)


def _maintain_cache(root: Path, stop: Event) -> None:
    while not stop.is_set():
        with suppress(OSError, ValueError, WatchAlreadyRunning):
            collect_cache(root)
        stop.wait(3600)


def run(
    workspace_path: str | Path | None = None,
    profile: ToolProfile = ToolProfile.DEFAULT,
    *,
    available_update: Version | None = None,
    approved_manifests: tuple[str, ...] | None = None,
    approved_monitors: tuple[SemanticWorkspace, ...] = (),
    sourcekit_lsp: Path | None = None,
    dart: DartPackage | None = None,
    lua: LuaPackage | None = None,
    php: PhpPackage | None = None,
    clangd: ClangPackage | None = None,
) -> None:
    """Run Synapse over stdio, allowing lazy initialization of new workspaces.

    The host supplies unstarted monitors and explicitly names any companion manifests.
    A SourceKit-LSP path enables saved Swift lookup only with an explicit, trusted root.
    """
    package = php or clangd or dart or lua
    if package is not None and (
        sum(x is not None for x in (php, clangd, dart, lua)) > 1
        or workspace_path is None
        or Path(workspace_path) != package.snapshot.root
        or sourcekit_lsp is not None
    ):
        raise ValueError("Choose one saved provider with its approved workspace")
    if workspace_path is None and os.getenv("_SYNAPSE_PLUGIN_CWD"):
        # The client launched inside its plugin cache, outside the user's project.
        instructions = "Pass the absolute project root as workspace_path on every call.\n"
        with ExitStack() as lifetime:
            plugin = PluginWorkspace(
                lifetime,
                approved_manifests=approved_manifests,
                approved_monitors=approved_monitors,
            )
            instructions += (
                VERIFIED_PATH_INSTRUCTIONS if plugin.granted_roots else SERVER_INSTRUCTIONS
            )
            server = FastMCP("synapse", instructions=instructions)
            register_tools(server, profile, workspace=plugin)
            server.run(transport="stdio")
        return
    workspace_root = configure_workspace(workspace_path)
    if read_metadata(workspace_root) is not None and db_file_path(workspace_root).is_file():
        status = read_watch_status(workspace_root)
        if status.running or not status.needs_reconcile:
            ensure_watch_daemon(workspace_root)
    exact = str(workspace_argument(workspace_path or ".")) == str(workspace_root)
    workspace = (
        select_workspace(workspace_root, approved_manifests, approved_monitors) if exact else None
    )
    if approved_manifests:
        if workspace is None:
            print(
                "Structural navigation only. Check SYNAPSE_TRUSTED_WORKSPACE and root.",
                file=sys.stderr,
            )
        elif isinstance(workspace, PathOwners):
            missing = sorted(lang for lang, owner in workspace.owners.items() if owner is None)
            missing.extend(
                f"{directory}/go.mod"
                for directory, owner in workspace.go_modules.items()
                if owner is None
            )
            if missing:
                print(
                    f"Verified paths unavailable for {', '.join(missing)} in this server. "
                    "Check approved manifests, local tools and project inputs.",
                    file=sys.stderr,
                )
    swift = None
    if (
        sourcekit_lsp is not None
        and workspace_path is not None
        and exact
        and is_trusted(workspace_root)
    ):
        swift = (workspace_root, sourcekit_lsp)
    instructions = VERIFIED_PATH_INSTRUCTIONS if workspace is not None else SERVER_INSTRUCTIONS
    if available_update is not None:
        notice = (
            f"Synapse {available_update} is available. Mention it once when convenient. "
            f"User options include `synapse update`, `synapse update --skip {available_update}`, "
            "or ignoring this reminder. Never update without explicit approval."
        )
        instructions += f"\n\n{notice}"
    server = (
        mcp
        if instructions == SERVER_INSTRUCTIONS and swift is None and package is None
        else FastMCP("synapse", instructions=instructions)
    )
    register_tools(
        server,
        profile,
        workspace=workspace,
        swift=swift,
        php=php,
        clangd=clangd,
        dart=dart,
        lua=lua,
    )
    stop = Event()
    policy = cache_policy()
    if policy and policy.enabled and not os.getenv("_SYNAPSE_PROBE"):
        with suppress(RuntimeError):
            Thread(target=_maintain_cache, args=(workspace_root, stop), daemon=True).start()
    try:
        with workspace.watch() if workspace is not None else nullcontext():
            server.run(transport="stdio")
    finally:
        stop.set()
