"""Isolated research entry point for host-approved tool directories."""

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

from synapse.cli.main import main
from synapse.core.semantics import TypeScriptCalls
from synapse.core.watch import SemanticWorkspace, project
from synapse.core.workspace import data_root


def external(file: Path, root: Path) -> bool:
    return (
        file.is_absolute()
        and not file.is_relative_to(root)
        and file.resolve(strict=True) == file
        and file.is_file()
    )


def discover(root: Path, *, bundle: Path | None = None) -> SemanticWorkspace | None:
    if not root.is_absolute() or os.environ.get("SYNAPSE_TRUSTED_WORKSPACE") != str(root):
        return None
    try:
        manifest = project._manifest(root)
        data = data_root()
    except (OSError, RuntimeError):
        return None
    if manifest not in ("Cargo.toml", "tsconfig.json") or data.is_relative_to(root):
        return None
    # The harness supplies ordered bin or npm roots. Never search from the checkout.
    folders = (
        [bundle]
        if bundle
        else [
            Path(directory)
            for directory in os.environ.get("REPLAY_TOOL_DIRS", "").split(os.pathsep)
        ]
    )
    helpers = bundle or data
    for folder in folders:
        try:
            if manifest == "Cargo.toml":
                analyzer = folder / "rust-analyzer"
                if not external(analyzer, root):
                    continue
                workspace = project._rust_workspace(root, analyzer, helpers / "scip")
                if workspace and workspace._version == "1.92.0 (ded5c06c 2025-12-08)":
                    return workspace
            else:
                package = folder / "typescript"
                metadata = package / "package.json"
                compiler = package / "lib/typescript.js"
                helper = helpers / "typescript/calls.cjs"
                if not all(external(file, root) for file in (metadata, compiler, helper)):
                    continue
                info = json.loads(metadata.read_bytes())
                if (
                    isinstance(info, dict)
                    and info.get("name") == "typescript"
                    and info.get("version") == TypeScriptCalls.VERSION
                ):
                    workspace = project._typescript_workspace(root, helper, compiler)
                    if workspace:
                        return workspace
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            continue
    return None


if __name__ == "__main__":
    with patch("synapse.mcp.server.project_workspace", discover):
        raise SystemExit(main())
