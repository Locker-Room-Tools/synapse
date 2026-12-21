"""Bound the managed directory name before joining it to a host path."""

import re
from pathlib import Path


def valid_slot(name: str, *, extended: bool) -> bool:
    if extended:
        return re.fullmatch(r"v[1-9][0-9]{0,8}", name) is not None
    return name in ("v1", "v2")


def read_slot(pointer: Path, *, extended: bool) -> str:
    with pointer.open("rb") as stream:
        name = stream.read(11).decode("ascii")
    if not valid_slot(name, extended=extended):
        raise ValueError("Invalid tool selection")
    return name
