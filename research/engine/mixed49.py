"""Measure interference between unrelated, pinned language corpora."""

import argparse
import os
from collections import Counter
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.engine.multi45 import prepare
from synapse.core.indexing import index_workspace
from synapse.core.watch.worker import WatchWorker

GROUPS = {
    "python": ("click", "_pytest"),
    "csharp": ("Dapper", "MediatR"),
    "go": ("gin", "cobra"),
    "rust": ("ripgrep", "json"),
    "typescript": (),
}
Site = tuple[str, str, int, int, str, str]
Target = tuple[str, str | None, str | None]


def references(root: Path) -> dict[Site, Target]:
    stats = index_workspace(root, force=True)
    assert not stats.failed_files
    result: dict[Site, Target] = {}
    with WatchWorker(root).index.transaction() as db:
        rows = db.execute(
            """SELECT f.language,r.file_id,r.start_line,r.start_byte_col,r.to_name,r.usage_kind,
                      r.resolution,r.to_symbol_id,s.language
               FROM relations r JOIN files f ON r.file_id=f.id
               LEFT JOIN symbols s ON s.id=r.to_symbol_id WHERE r.kind='references'"""
        )
        for language, path, line, col, name, use, method, target, owner in rows:
            key = (language, path, line, col, name, use or "")
            assert key not in result, key
            result[key] = (method, target, owner)
    print(root.name, stats.total_files, stats.total_symbols, len(result), flush=True)
    return result


def compare(archives: Path, vscode: Path, base: Path) -> None:
    mixed = base / "mixed"
    mixed.mkdir()
    isolated: dict[Site, Target] = {}
    for language, projects in GROUPS.items():
        root = base / language
        root.mkdir()
        for project in projects:
            prepare(archives, project, root / project)
        if language == "typescript":
            directory = vscode / "src/vs/platform/agentHost/node/copilot"
            (root / "ts").mkdir()
            for source in directory.glob("*.ts"):
                copyfile(source, root / "ts" / source.name)
            assert any((root / "ts").iterdir())
        isolated.update(references(root))
        for folder in root.iterdir():
            if folder.is_dir() and not folder.name.startswith("."):
                folder.rename(mixed / folder.name)
    actual = references(mixed)
    assert actual.keys() == isolated.keys()
    foreign = Counter(
        (site[0], owner, method)
        for site, (method, _, owner) in actual.items()
        if owner and site[0] != owner
    )
    changes = Counter(
        (isolated[site][0], target[0])
        for site, target in actual.items()
        if isolated[site] != target
    )
    print("foreign", foreign.total(), foreign)
    print("changed", changes.total(), changes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archives", type=Path)
    cli.add_argument("vscode", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        with patch.dict(
            os.environ, SYNAPSE_DATA_DIR=str(base / "data"), SYNAPSE_NO_IGNORE_BOOTSTRAP="1"
        ):
            compare(args.archives, args.vscode, base)
