"""Explicit offline capture and replay for the five cycle 10 Rust controls."""

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from synapse.core.index import SymbolIndex, hash_source
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_backend_target
from synapse.core.semantics import BatchManifest, Snapshot, load_rust_scip
from synapse.core.workspace import db_path

CONTROLS = {
    "matchit": ("src/router.rs", (40,)),
    "memchr": ("src/memmem/searcher.rs", (80, 91, 115, 135)),
    "foldhash": ("src/seed.rs", (65,)),
    "bytes": ("src/bytes.rs", (1002, 1197, 1274)),
    "httparse": ("src/lib.rs", (913, 1141, 1201)),
}


def inputs(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and p.suffix in {".rs", ".toml", ".lock"}
    }


def export(
    folder: Path, binary: Path, root: Path, name: str, *, config: Path | None = None
) -> bytes:
    if os.environ.get("CARGO_NET_OFFLINE") != "true":
        raise ValueError("Set CARGO_NET_OFFLINE=true for the frozen corpus")
    artifact = folder / f"{name}.scip"
    decoded = folder / f"{name}.json"
    with (folder / f"{name}.log").open("wb") as log:
        subprocess.run(
            [
                binary,
                "scip",
                ".",
                "--output",
                artifact,
                *(["--config-path", str(config)] if config else []),
            ],
            cwd=root,
            stdout=log,
            stderr=log,
            check=True,
            timeout=90,
        )
    subprocess.run(["node", folder / "scip10.mjs", artifact, decoded], check=True, timeout=30)
    return decoded.read_bytes()


def run(folder: Path, binary: Path) -> None:
    if os.environ.get("CARGO_NET_OFFLINE") != "true":
        raise ValueError("Set CARGO_NET_OFFLINE=true for the frozen corpus")
    host = subprocess.check_output(["rustc", "-vV"], text=True).split("host: ")[1].splitlines()[0]
    if os.environ.get("CARGO_BUILD_TARGET", host) != "aarch64-apple-darwin":
        raise ValueError("The frozen NEON controls require aarch64-apple-darwin")
    version = (
        subprocess.check_output([binary, "--version"], text=True)
        .strip()
        .removeprefix("rust-analyzer ")
    )
    for name, (file, lines) in CONTROLS.items():
        (root,) = (folder / "crates").glob(name + "-[0-9]*")
        sources = inputs(root)
        snapshot = Snapshot.capture(
            root,
            sources,
            provider="rust-analyzer",
            version=version,
            build="aarch64-apple-darwin/default",
            generation="frozen-cargo-1",
        )
        payload = export(folder, binary, root, name)
        if inputs(root) != sources:
            raise ValueError("Sources changed during export")
        manifest = BatchManifest(snapshot, hash_source(payload))
        (folder / f"{name}.manifest").write_text(json.dumps(asdict(manifest), default=str))
        replay(root, manifest, name, file, lines, payload)


def replay(
    root: Path,
    manifest: BatchManifest,
    name: str,
    file: str,
    lines: tuple[int, ...],
    payload: bytes,
) -> None:
    uses = load_rust_scip(payload, manifest, sources=inputs(root))
    stats = index_workspace(root)
    assert not stats.failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    print(name, len(uses), flush=True)
    for line in lines:
        # Select the named function occurrence, excluding arguments and field access.
        (facts,) = [
            rows
            for (path, _), rows in uses.items()
            if path == file
            and rows[0].site.original[0] + 1 == line
            and rows[0].symbol.endswith("ptr_map()." if name == "bytes" else "().")
        ]
        binding, reply = inspect_backend_target(
            index, facts, workspace_root=root, current=lambda: manifest.snapshot
        )
        assert binding.role == "reference" and binding.gap == "unverified-site"
        assert reply and len(reply) <= 2400 * 4
        assert json.loads(reply)["symbols"][0]["h"] == binding.handle
        (target,) = facts[0].targets
        dest = target.file, target.original[0] + 1
        if name == "matchit":
            assert dest == ("src/tree.rs", 54)
        elif name == "bytes":
            assert dest == ("src/bytes.rs", 1590)
        elif name == "httparse":
            assert target.file == "src/simd/neon.rs"
        print(line, dest, binding.gap, len(reply), flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
