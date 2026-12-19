"""Select one family at startup without changing the installed server."""

import os
import sys
from pathlib import Path
from unittest.mock import patch

from synapse.cli.main import main
from synapse.core.watch import SemanticWorkspace, project
from synapse.core.workspace import data_root

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from research.navigation.host57 import discover
from research.navigation.host60 import audit, selected


def independent(root: Path) -> SemanticWorkspace | None:
    if not root.is_absolute() or os.environ.get("SYNAPSE_TRUSTED_WORKSPACE") != str(root):
        return None
    try:
        manifest = project._manifest(root)
        if manifest is None:
            return None
        family = {"Cargo.toml": "rust", "tsconfig.json": "typescript"}.get(manifest)
        if family is None:
            return project.project_workspace(root)
        data = data_root()
        store = data / "managed" / family
        if data.is_relative_to(root) or store.resolve() != store:
            return None
        try:
            (store / "active").lstat()
        except FileNotFoundError:
            return project.project_workspace(root)
        bundle = selected(store)
        return discover(root, bundle=bundle) if bundle else None
    except (OSError, RuntimeError, ValueError):
        return None


if __name__ == "__main__":
    sys.addaudithook(audit)
    with patch("synapse.mcp.server.project_workspace", independent):
        raise SystemExit(main())
