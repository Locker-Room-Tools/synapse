"""Pin one approved installation for an isolated cycle 60 stdio server."""

import hashlib
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from synapse.cli.main import main
from synapse.core.watch import SemanticWorkspace

if __name__ == "__main__":
    # The installed interpreter runs with -I. Import only the trusted replay code.
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from research.navigation.host57 import discover

Inventory = dict[Path, tuple[int, bytes]]


def inventory(folder: Path) -> Inventory:
    files: Inventory = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError(path)
        if path.is_file():
            with path.open("rb") as stream:
                files[path.relative_to(folder)] = (
                    path.stat().st_mode,
                    hashlib.file_digest(stream, "sha256").digest(),
                )
    return files


def activate(folder: Path, expected: Inventory) -> bool:
    # Single updater in a private host directory. Keep both sets until all clients exit.
    if folder.name not in ("v1", "v2") or folder.resolve(strict=True) != folder:
        return False
    if not expected or inventory(folder) != expected:
        return False
    pointer = folder.parent / "active"
    with TemporaryDirectory(dir=folder.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_text(folder.name)
        pending.replace(pointer)
    return True


def selected(store: Path) -> Path | None:
    try:
        pointer = store / "active"
        if pointer.resolve(strict=True) != pointer or not pointer.is_file():
            return None
        with pointer.open() as stream:
            name = stream.read(3)
        folder = store / name
        if name in ("v1", "v2") and folder.resolve(strict=True) == folder and folder.is_dir():
            return folder
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def audit(event: str, args: tuple[Any, ...]) -> None:
    if event != "subprocess.Popen":
        return
    binary, argv, cwd, _ = args
    command = list(map(str, argv))
    if Path(binary).name == "rust-analyzer" and (len(command) == 1 or command[1] == "scip"):
        row = ["lsp" if len(command) == 1 else "scip", str(binary)]
    elif len(command) == 3 and command[1].endswith("/calls.cjs"):
        row = ["typescript", *command[1:]]
    elif command[-1].endswith("/index.json") and "--input-type=module" in command:
        row = ["decoder", str(cwd)]
    else:
        return
    with Path(os.environ["REPLAY_LOG"]).open("a") as log:
        print(json.dumps(row), file=log)


if __name__ == "__main__":
    bundle = selected(Path(os.environ["REPLAY_STORE"]))

    def pinned(root: Path) -> SemanticWorkspace | None:
        return discover(root, bundle=bundle) if bundle else None

    sys.addaudithook(audit)
    with patch("synapse.mcp.server.project_workspace", pinned):
        raise SystemExit(main())
