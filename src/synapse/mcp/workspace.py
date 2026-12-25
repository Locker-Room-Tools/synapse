"""Default workspace context for MCP tools."""

import os
from contextlib import ExitStack
from pathlib import Path
from threading import Lock

from synapse.core.watch import PathOwners, SemanticWorkspace, approved_workspace, project_workspace
from synapse.core.workspace import detect_workspace_root, require_workspace_path

_workspace_root: Path | None = None


class PluginWorkspace:
    """Select host-authorized monitors once, on the first visit to the granted root."""

    def __init__(
        self,
        lifetime: ExitStack,
        *,
        approved_manifests: tuple[str, ...] | None = None,
        approved_monitors: tuple[SemanticWorkspace, ...] = (),
    ) -> None:
        self._lifetime = lifetime
        self._approved = approved_manifests
        self._monitors = approved_monitors
        self._grant = os.getenv("SYNAPSE_TRUSTED_WORKSPACE")
        self._lock = Lock()
        self._selected = False
        self._workspace: SemanticWorkspace | PathOwners | None = None

    def select(self, root: Path) -> SemanticWorkspace | PathOwners | None:
        if self._grant != str(root):
            return None
        with self._lock:
            if not self._selected:
                workspace = (
                    project_workspace(root)
                    if self._approved is None and not self._monitors
                    else approved_workspace(root, self._approved or (), monitors=self._monitors)
                )
                if workspace is not None:
                    self._lifetime.enter_context(workspace.watch())
                self._workspace = workspace
                self._selected = True
            return self._workspace


def configure_workspace(path: str | Path | None = None) -> Path:
    """Set the default workspace used by MCP tools when no path is supplied."""
    global _workspace_root
    _workspace_root = (
        detect_workspace_root(Path.cwd()) if path is None else require_workspace_path(path)
    )
    return _workspace_root


def current_workspace() -> Path:
    """Return the configured default workspace, falling back to the process cwd."""
    if os.getenv("_SYNAPSE_PLUGIN_CWD"):
        raise ValueError("Pass the absolute project root as workspace_path on every plugin call.")
    if _workspace_root is not None:
        return _workspace_root
    return detect_workspace_root(Path.cwd())
