"""Prepare offline wheel fixtures from uv's unpacked cache and check a host inventory."""

import csv
import hashlib
import json
import stat
import subprocess
import sys
from base64 import urlsafe_b64encode
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def wheels(base: Path) -> None:
    cache = Path(subprocess.check_output(["uv", "cache", "dir"], text=True).strip())
    # shortcut: uv 0.11 wheels-v6 fixture layout, replace with original wheels for distribution.
    for meta in sorted((base / "resolved").glob("*.dist-info")):
        name, version = meta.name.removesuffix(".dist-info").rsplit("-", 1)
        if name == "locker_room_tools_synapse_mcp":
            continue
        folder = cache / "wheels-v6/pypi" / name.replace("_", "-")
        (source,) = [
            d
            for d in folder.glob(version + "-*")
            if d.is_dir()
            and (d / meta.name / "WHEEL").is_file()
            and (d / meta.name / "WHEEL").read_bytes() == (meta / "WHEEL").read_bytes()
        ]
        dest = base / "inputs/wheels" / f"{name}-{source.name}.whl"
        with (
            ZipFile(dest, "x", compression=ZIP_DEFLATED, compresslevel=1) as archive,
            (source / meta.name / "RECORD").open(newline="") as stream,
        ):
            for rel, digest, size in csv.reader(stream):
                file = source / rel
                assert file.resolve(strict=True).is_relative_to(source.resolve())
                if rel != f"{meta.name}/RECORD":
                    raw = file.read_bytes()
                    actual = urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
                    assert digest == f"sha256={actual}" and int(size) == len(raw), file
                archive.write(file, rel)


def inventory(root: Path) -> dict[str, list[str | int]]:
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError(f"Unexpected root {root}")
    rows: dict[str, list[str | int]] = {}
    for file in sorted(root.rglob("*")):
        info = file.lstat()
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f"Unexpected entry {file}")
        with file.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        rows[file.relative_to(root).as_posix()] = [stat.S_IMODE(info.st_mode), info.st_size, digest]
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    action, folder = sys.argv[1:]
    base = Path(folder).resolve()
    approval = base / "approved.json"
    if action == "prepare":
        wheels(base)
        with approval.open("x") as output:
            json.dump(inventory(base / "inputs"), output, sort_keys=True, indent=1)
    elif action == "check":
        if inventory(base / "inputs") != json.loads(approval.read_text()):
            raise SystemExit("Release input mismatch")
        print("Verified host inventory")
    else:
        raise SystemExit("Expected prepare or check")
