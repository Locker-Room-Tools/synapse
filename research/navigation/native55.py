"""Separate Node process reuse from TypeScript program reuse on the same edits."""

import asyncio
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.native52 import frames
from research.navigation.native53 import live, reference


def compare(cache: Path, base: Path) -> None:
    compiler = cache / "cycle31/tools/node_modules/typescript/lib/typescript.js"
    python = cache / "cycle51/venv/bin/python"
    root = base / "mixed"
    root.mkdir()
    cases = reference(root, compiler, frames()[:2])
    for trial in range(3):
        print("trial", trial + 1)
        for mode in ("fresh", "resident", "service"):
            with patch.dict(
                os.environ,
                SYNAPSE_DATA_DIR=str(base / f"data-{trial}-{mode}"),
                SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
                SYNAPSE_SHARED_WATCH="1",
                SYNAPSE_WATCH_EVENTS="1",
            ):
                asyncio.run(live(root, compiler, cases, python, mode))


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        compare(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
