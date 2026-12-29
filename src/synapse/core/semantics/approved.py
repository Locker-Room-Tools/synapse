"""Read explicitly approved sources for local saved-file providers."""

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from synapse.core.trust import is_trusted


def check_approval(root: Path, binary: Path) -> None:
    if (
        os.name != "posix"
        or not root.is_absolute()
        or not is_trusted(root)
        or root.resolve(strict=True) != root
        or not binary.is_absolute()
        or binary.is_relative_to(root)
        or binary.resolve(strict=True) != binary
        or not binary.is_file()
        or not os.access(binary, os.X_OK)
    ):
        raise PermissionError


@contextmanager
def directory_fd(root: Path, parts: tuple[str, ...]) -> Iterator[int]:
    # Open each component relative to its parent so a symlink swap cannot redirect a read.
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for directory in parts:
            child = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_source(root: Path, name: str, limit: int) -> bytes:
    if Path(name).is_absolute() or ".." in Path(name).parts:
        raise ValueError
    with (
        directory_fd(root, Path(name).parts[:-1]) as fd,
        os.fdopen(
            os.open(Path(name).name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb"
        ) as stream,
    ):
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError
        raw = stream.read(limit + 1)
        if len(raw) != info.st_size:
            raise ValueError
        return raw
