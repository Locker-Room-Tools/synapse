"""Default workspace context for MCP tools."""

import os
from contextlib import ExitStack, suppress
from pathlib import Path
from threading import Lock

from synapse.core.watch import (
    PathOwners,
    SemanticWorkspace,
    approved_workspace,
    is_csharp_entry,
    project_workspace,
)
from synapse.core.workspace import detect_workspace_root, require_workspace_path

_workspace_root: Path | None = None


def select_workspace(
    root: Path,
    manifests: tuple[str, ...] | None,
    monitors: tuple[SemanticWorkspace, ...],
) -> SemanticWorkspace | PathOwners | None:
    if os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(root):
        return None
    if manifests is None and not monitors:
        project = os.getenv("SYNAPSE_CSHARP_PROJECT")
        if project is None:
            return project_workspace(root)
        if not is_csharp_entry(project):
            return None
        manifests = (project,)
    return approved_workspace(root, manifests or (), monitors=monitors)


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
        self.granted_root: Path | None = None
        grant = os.getenv("SYNAPSE_TRUSTED_WORKSPACE")
        if grant and Path(grant).is_absolute():
            with suppress(OSError, RuntimeError, ValueError):
                root = require_workspace_path(grant)
                if str(root) == grant:
                    self.granted_root = root
        self._lock = Lock()
        self._selected = False
        self._workspace: SemanticWorkspace | PathOwners | None = None

    def selected(self, root: Path) -> SemanticWorkspace | PathOwners | None:
        """Reuse only an already selected monitor for optional inspection evidence."""
        if self.granted_root != root or not self._lock.acquire(blocking=False):
            return None
        try:
            return self._workspace
        finally:
            self._lock.release()

    def select(self, root: Path) -> SemanticWorkspace | PathOwners | None:
        if self.granted_root is None or str(self.granted_root) != str(root):
            return None
        with self._lock:
            if not self._selected:
                workspace = select_workspace(root, self._approved, self._monitors)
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
