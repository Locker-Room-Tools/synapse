"""Measure private staging and optional compression on SQLite backups."""

import hashlib
import importlib
import json
import shutil
import sqlite3
import sys
import tempfile
import zlib
from collections.abc import Callable
from contextlib import closing, suppress
from pathlib import Path
from statistics import median
from time import process_time

from synapse.core.indexing.branches import clone_snapshot


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def measure(database: Path, rounds: int = 3) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "source.sqlite"
        with (
            closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as reader,
            closing(sqlite3.connect(source)) as writer,
        ):
            reader.backup(writer)
            writer.execute("PRAGMA journal_mode=delete")
        original = digest(source)
        packed = folder / "packed"
        output = folder / "restored.sqlite"
        methods: dict[str, tuple[Callable[[bytes], bytes], Callable[[bytes], bytes]]] = {
            "zlib1": (lambda b: zlib.compress(b, 1), zlib.decompress)
        }
        with suppress(ImportError):
            zstd = importlib.import_module("compression.zstd")
            methods["zstd1"] = (lambda b: zstd.compress(b, level=1), zstd.decompress)
        for method in ["copy", "clone", *methods]:
            writes = []
            reads = []
            for _ in range(rounds):
                size = source.stat().st_size
                if method in methods:
                    encode, decode = methods[method]
                    start = process_time()
                    size = packed.write_bytes(encode(source.read_bytes()))
                    writes.append(process_time() - start)
                output.touch(mode=0o600)
                start = process_time()
                if method == "clone":
                    if not clone_snapshot(source, output):
                        output.unlink()
                        break
                elif method == "copy":
                    shutil.copyfile(source, output)
                else:
                    output.write_bytes(decode(packed.read_bytes()))
                reads.append(process_time() - start)
                assert digest(output) == original
                with output.open("r+b") as stream:
                    stream.write(b"changed")
                assert digest(source) == original
                output.unlink()
            if len(reads) != rounds:
                print(
                    json.dumps(
                        dict(database=database.parent.name, method=method, skipped="unavailable")
                    ),
                    flush=True,
                )
                continue
            print(
                json.dumps(
                    dict(
                        database=database.parent.name,
                        method=method,
                        raw=source.stat().st_size,
                        size=size,
                        encode_ms=round(1000 * median(writes or [0.0]), 2),
                        restore_ms=round(1000 * median(reads), 2),
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        measure(Path(arg))
