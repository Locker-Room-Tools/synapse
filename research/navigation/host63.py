"""Exercise candidate family directories with the installed probes and providers."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

from synapse.cli.main import main
from synapse.core.watch import SemanticWorkspace, project
from synapse.core.workspace import data_root

ENTRIES = {
    "go": "synapse-go",
    "csharp": "RoslynProject.dll",
    "python": "langserver.index.js",
    "typescript": "calls.cjs",
}
BUILD_HOST = "BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll"


def select(root: Path, *, preflight: bool = True) -> SemanticWorkspace | None:
    if not root.is_absolute() or os.environ.get("SYNAPSE_TRUSTED_WORKSPACE") != str(root):
        return None
    try:
        manifest = project._manifest(root)
        if not manifest:
            return None
        if manifest.endswith(".csproj"):
            family = "csharp"
        elif manifest in ("go.mod", "pyrightconfig.json"):
            family = "go" if manifest == "go.mod" else "python"
        else:
            return project.project_workspace(root)
        slot = project._active_bundle(root, data_root() / "managed" / family)
        if slot is None:
            return project.project_workspace(root)
        helper = slot / ENTRIES[family]
        if helper.resolve(strict=True) != helper or not helper.is_file():
            return None
        if family == "go":
            return project._go_workspace(root, helper)
        if family == "csharp":
            host = slot / BUILD_HOST
            if preflight and (host.resolve(strict=True) != host or not host.is_file()):
                return None
            return project._csharp_workspace(root, manifest, helper)
        return project._python_workspace(root, helper)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return None


def audit(event: str, args: tuple[Any, ...]) -> None:
    if event == "subprocess.Popen":
        _, argv, cwd, _ = args
        command = list(map(str, argv))
        if not any(Path(s).name in (*ENTRIES.values(), "index.js") for s in command[:2]):
            return
        row = [str(cwd), *command]
    elif event == "tempfile.mkdtemp":
        row = ["temp", str(args[0])]
    else:
        return
    with Path(os.environ["REPLAY_LOG"]).open("a") as log:
        print(json.dumps(row), file=log)


def check(root: Path) -> None:
    host = select(root, preflight=False)
    if host is None:
        print("rejected at startup")
        return
    with host.watch(events=False):
        deadline = time.monotonic() + 45
        while host.error is None:
            assert host.calls() is None, "incomplete set published a batch"
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert host.calls() is None
        print("accepted at startup, withheld batch", host.error)


if __name__ == "__main__":
    if "REPLAY_LOG" in os.environ:
        sys.addaudithook(audit)
    if os.environ.get("REPLAY_OBSERVE_ONLY") == "1":
        raise SystemExit(main())
    if sys.argv[1] == "check":
        check(Path(sys.argv[2]))
    else:
        with patch("synapse.mcp.server.project_workspace", select):
            raise SystemExit(main())
