"""FastMCP server skeleton for Synapse."""

import os
from contextlib import suppress
from inspect import getdoc
from pathlib import Path
from threading import Event, Thread
from weakref import WeakKeyDictionary

from mcp.server.fastmcp import FastMCP
from packaging.version import Version

from synapse.core.cache import cache_policy, collect_cache
from synapse.core.watch.daemon import ensure_watch_daemon
from synapse.core.watch.state import read_watch_status
from synapse.core.watch.supervisor import WatchAlreadyRunning
from synapse.core.workspace import db_file_path, read_metadata
from synapse.mcp.instructions import SERVER_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile, specs_for_profile
from synapse.mcp.workspace import configure_workspace

mcp = FastMCP("synapse", instructions=SERVER_INSTRUCTIONS)

# Keyed by the live server, never by id(): a dead server's entry must die with it,
# or a new server allocated at a recycled address inherits its registration state.
_registered: WeakKeyDictionary[FastMCP, set[str]] = WeakKeyDictionary()


def register_tools(server: FastMCP, profile: ToolProfile) -> None:
    """Register the profile's tools on a server, skipping already-registered names."""
    names = _registered.setdefault(server, set())
    for spec in specs_for_profile(profile):
        if spec.func.__name__ not in names:
            # Normalize docstring indentation on Python versions before 3.13.
            server.tool(description=getdoc(spec.func), structured_output=spec.structured_output)(
                spec.func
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
) -> None:
    """Run Synapse over stdio, allowing lazy initialization of new workspaces."""
    workspace_root = configure_workspace(workspace_path)
    if read_metadata(workspace_root) is not None and db_file_path(workspace_root).is_file():
        status = read_watch_status(workspace_root)
        if status.running or not status.needs_reconcile:
            ensure_watch_daemon(workspace_root)
    server = mcp
    if available_update is not None:
        notice = (
            f"Synapse {available_update} is available. Mention it once when convenient. "
            f"User options include `synapse update`, `synapse update --skip {available_update}`, "
            "or ignoring this reminder. Never update without explicit approval."
        )
        server = FastMCP("synapse", instructions=f"{SERVER_INSTRUCTIONS}\n\n{notice}")
    register_tools(server, profile)
    stop = Event()
    policy = cache_policy()
    if policy and policy.enabled and not os.getenv("_SYNAPSE_PROBE"):
        with suppress(RuntimeError):
            Thread(target=_maintain_cache, args=(workspace_root, stop), daemon=True).start()
    try:
        server.run(transport="stdio")
    finally:
        stop.set()
