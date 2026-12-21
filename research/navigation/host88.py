"""Publish a checked tool directory in a private, single-writer host store."""

import shutil
import stat
from collections.abc import Awaitable, Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation.host60 import Inventory, activate, inventory, selected


def validate(folder: Path, expected: Inventory) -> None:
    if folder.resolve(strict=True) != folder or not folder.is_dir():
        raise ValueError("Invalid host directory")
    for path in folder.rglob("*"):
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) and (
            not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
        ):
            raise ValueError("Linked or special host file")
    if inventory(folder) != expected:
        raise ValueError("Unexpected tool inventory")


async def install(
    root: Path,
    store: Path,
    slot: str,
    artifact: Path,
    expected: Inventory,
    check: Callable[[Path], Awaitable[None]],
) -> Path:
    root = root.resolve(strict=True)
    if (
        store.name not in ("rust", "typescript", "python", "csharp")
        or slot not in ("v1", "v2")
        or store.resolve() != store
        or not expected
    ):
        raise ValueError("Invalid host destination")
    for left, right in ((root, store), (root, artifact), (store, artifact)):
        if left.is_relative_to(right) or right.is_relative_to(left):
            raise ValueError("Overlapping host paths")
    current = selected(store)
    if current is None and (store / "active").exists(follow_symlinks=False):
        raise ValueError("Invalid active selection")
    folder = store / slot
    occupied = folder.exists(follow_symlinks=False)
    if occupied:
        validate(folder, expected)
    validate(artifact, expected)
    store.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=store) as tmp:
        data = Path(tmp) / "data"
        pending = data / "managed" / store.name / slot
        shutil.copytree(artifact, pending, symlinks=True)
        validate(pending, expected)
        if not activate(pending, expected):
            raise ValueError("Changed before probe")
        await check(data)
        validate(pending, expected)
        if not occupied:
            pending.rename(folder)
    validate(folder, expected)
    if current != folder and not activate(folder, expected):
        raise ValueError("Changed before activation")
    return folder
