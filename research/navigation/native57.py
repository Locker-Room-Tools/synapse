"""Replay fixed and externally supplied Rust and TypeScript tools over stdio."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.native31 import codec
from research.navigation.native34 import labels, paths, validate
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

ENTRY = Path(__file__).with_name("host57.py").resolve()


def controls(root: Path, rust: bool) -> tuple[Path, Path, Path]:
    shadow = root / ("bin" if rust else "node_modules")
    linked = root.parent / f"{root.name}-links"
    wrong = root.parent / f"{root.name}-old"
    for folder in (shadow, linked, wrong):
        folder.mkdir()
    if rust:
        tool = shadow / "rust-analyzer"
        tool.write_text('#!/bin/sh\ntouch "$REPLAY_MARKER"\n')
        tool.chmod(0o700)
        (linked / tool.name).symlink_to(tool)
        old = wrong / tool.name
        old.write_text(
            "#!/bin/sh\n"
            'case "$1" in\n'
            '  --version) echo "rust-analyzer 0.1" ;;\n'
            '  --help) echo "rust-analyzer scip --config-path" ;;\n'
            '  *) touch "$REPLAY_MARKER" ;;\n'
            "esac\n"
        )
        old.chmod(0o700)
    else:
        (root / "package.json").write_text("{}")
        for folder in (shadow, linked, wrong):
            package = folder / "typescript"
            (package / "lib").mkdir(parents=True)
            version = "6.0.2" if folder == wrong else "6.0.3"
            (package / "package.json").write_text(
                json.dumps(dict(name="typescript", version=version))
            )
            compiler = package / "lib/typescript.js"
            if folder == linked:
                compiler.symlink_to(shadow / "typescript/lib/typescript.js")
            else:
                compiler.write_text(
                    'require("node:fs").writeFileSync(process.env.REPLAY_MARKER, "ran")'
                )
    return shadow, linked, wrong


async def run(cache: Path, base: Path) -> None:
    python = cache / "cycle57/venv/bin/python"
    data = base / "data"
    marker = base / "unexpected"
    os.environ.update(SYNAPSE_DATA_DIR=str(data), REPLAY_MARKER=str(marker))
    rust = cache / "cycle09"
    modules = cache / "cycle31/tools/node_modules"
    shutil.copytree(rust / "batch/node_modules", data / "scip/node_modules")
    (data / "typescript").mkdir()
    shutil.copy("backends/typescript/calls.cjs", data / "typescript")
    shutil.copytree(rust / "crates/matchit-0.8.4", base / "rust")
    node = shutil.which("node")
    assert node
    codec(
        base / "typescript",
        modules / "@jridgewell/sourcemap-codec",
        modules / "typescript",
        Path(node),
    )

    async def compare(language: str, approved: Path) -> None:
        root = base / language
        shadow, linked, wrong = controls(root, language == "rust")
        cases = [c for c in labels() if c.language == language]
        for case in cases:
            validate(root, case)
        ids: dict[str, str] = {}

        async def replay(
            state: str, *folders: Path, verified: bool = False, grant: bool = True
        ) -> list[str]:
            print(language, state)
            with patch.dict(os.environ, REPLAY_TOOL_DIRS=os.pathsep.join(map(str, folders))):
                rows = await paths(
                    python,
                    root,
                    cases,
                    verified,
                    ids,
                    grant=grant,
                    entry=ENTRY if folders else None,
                )
            assert not marker.exists() and set(rows) <= {"hit", "miss"}
            return rows

        try:
            structural = await replay("fixed missing")
            assert await replay("untrusted", approved, grant=False) == structural
            assert await replay("missing", base / "absent") == structural
            assert await replay("shadows", shadow, linked) == structural
            found = await replay("external", shadow, linked, wrong, approved, verified=True)
            assert await replay("incompatible restart", wrong) == structural
            assert await replay("recovered", approved, verified=True) == found
            if language == "rust":
                (data / "bin").mkdir()
                shutil.copy(approved / "rust-analyzer", data / "bin")
            else:
                shutil.copytree(
                    approved / "typescript", data / "typescript/node_modules/typescript"
                )
            fixed = await replay("fixed", verified=True)
            assert fixed == found
            assert await replay("fixed untrusted", grant=False) == structural
            print(
                language,
                "equal",
                len(found),
                "verified",
                found.count("hit"),
                "structural",
                structural.count("hit"),
            )
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)

    await compare("rust", rust / "bin")
    await compare("typescript", modules)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
