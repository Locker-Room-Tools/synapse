"""Restrict a pinned trial server to its single disposable source tree."""

import os
from pathlib import Path
from unittest.mock import patch

from synapse.core.watch.daemon import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp import server, tools


def main() -> None:
    root = Path.cwd()
    if root != Path(os.environ["SYNAPSE_DATA_DIR"]).parent / "workspace":
        raise RuntimeError("Wrong trial directory")
    if not Path(tools.__file__).is_relative_to(Path(os.environ["PYTHONPATH"])):
        raise RuntimeError("Wrong Synapse runtime")

    def only_root(path: str | Path = ".") -> Path:
        if Path(path).resolve() != root:
            raise ValueError("Outside trial workspace")
        return root

    try:
        with patch.object(tools, "_workspace_root", only_root):
            server.run(root)
    finally:
        request_watch_stop(root)
        if not wait_for_watch_to_stop(root):
            raise RuntimeError("Trial watcher did not stop")


if __name__ == "__main__":
    main()
