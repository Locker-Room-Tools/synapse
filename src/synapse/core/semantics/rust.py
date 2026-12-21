"""Explicit offline rust-analyzer producer for a trusted local Cargo project."""

import asyncio
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from threading import Event

from tree_sitter import Parser

from synapse.core.index import SymbolIndex, hash_source
from synapse.core.indexing import iter_source_entries
from synapse.core.languages import get_installed_language
from synapse.core.semantics.evidence import BatchManifest, Evidence, Snapshot
from synapse.core.semantics.process import async_process, cancellable
from synapse.core.semantics.rust_calls import rust_call
from synapse.core.semantics.rust_lsp import Point, hierarchy
from synapse.core.semantics.rust_scip import load_rust_scip, rust_location
from synapse.core.workspace import db_file_path

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]
type Sites = dict[str, dict[int, Point]]

# Resolve generated bindings from the explicitly selected tools directory, outside the project.
_DECODE = """
import { fromBinary, toJson } from "@bufbuild/protobuf"
import { IndexSchema } from "@scip-code/scip"
import { readFileSync, writeFileSync } from "node:fs"
const index = fromBinary(IndexSchema, readFileSync(process.argv[1]))
writeFileSync(process.argv[2], JSON.stringify(toJson(IndexSchema, index)))
"""


def _sites(root: Path, sources: Mapping[str, bytes], expected: Mapping[str, str]) -> Sites | None:
    """Return None only while a declared Rust input is missing or behind."""
    selected: Sites = {}
    db = db_file_path(root)
    if not db.is_file():
        return None
    with SymbolIndex(db, read_only=True).read_session() as reads:
        files = reads.indexed_files_by_path()
        if any(
            path not in files or files[path].content_hash != digest
            for path, digest in expected.items()
        ):
            return None
        parser = Parser(get_installed_language("rust"))
        for path in expected:
            file = files[path]
            raw = sources[file.path]
            tree = parser.parse(raw)
            symbols, refs = reads.file_graph(file.id)
            owners: dict[str, Point] = {}
            for symbol in symbols:
                if symbol["kind"] not in ("function", "method"):
                    continue
                node = tree.root_node.descendant_for_byte_range(
                    symbol["start_byte"], symbol["end_byte"]
                )
                if (
                    node
                    and node.type == "function_item"
                    and (name := node.child_by_field_name("name"))
                ):
                    owners[symbol["id"]] = (name.start_point.row, name.start_point.column)
            starts = [0, *(i + 1 for i, c in enumerate(raw) if c == 10)]
            for row in refs:
                if row["kind"] != "references" or row["from_symbol_id"] not in owners:
                    continue
                line, col = row["start_line"], row["start_byte_col"]
                if line is None or col is None:
                    continue
                pos = rust_location(
                    file.path, raw, [line - 1, col - 1, col - 1], starts=starts
                ).start
                selected.setdefault(file.path, {})[pos] = owners[row["from_symbol_id"]]
    return selected


async def _await_sites(snap: Snapshot, sources: Mapping[str, bytes]) -> Sites:
    hashes = dict(snap.hashes)
    expected = {
        path: hashes[path]
        for _, path, language in iter_source_entries(snap.root)
        if language == "rust" and path in hashes
    }
    # Release the read transaction between probes. Keep the completed export.
    while (sites := _sites(snap.root, sources, expected)) is None:
        await asyncio.sleep(0.2)
    return sites


def _environment(target_dir: Path | None = None) -> dict[str, str]:
    env = {**os.environ, "CARGO_NET_OFFLINE": "true", "RUSTUP_AUTO_INSTALL": "0"}
    if target_dir is not None:
        env.update(CARGO_TARGET_DIR=str(target_dir), CARGO_BUILD_BUILD_DIR=str(target_dir))
    return env


def _check_workspace(
    root: Path, sources: Mapping[str, bytes], target_dir: Path, output: bytes
) -> None:
    metadata = json.loads(output)
    if Path(metadata["workspace_root"]).resolve() != root or not metadata["packages"]:
        raise ValueError("Unexpected Cargo workspace")
    for key in ("target_directory", "build_directory"):
        if (
            not Path(metadata.get(key, metadata["target_directory"]))
            .resolve()
            .is_relative_to(target_dir)
        ):
            raise ValueError("Unexpected Cargo build directory")
    for package in metadata["packages"]:
        if package["source"] is not None:
            continue
        for path in [package["manifest_path"], *(t["src_path"] for t in package["targets"])]:
            if Path(path).resolve().relative_to(root).as_posix() not in sources:
                raise ValueError("Untracked local Cargo input")


async def _check_features(
    root: Path, cargo: Mapping[str, object], sources: Mapping[str, bytes], target_dir: Path | None
) -> None:
    # rust-analyzer can emit a partial default graph after Cargo rejects a feature.
    features = cargo.get("features", [])
    no_defaults = cargo.get("noDefaultFeatures", False)
    if not isinstance(no_defaults, bool):
        raise ValueError("Invalid cargo.noDefaultFeatures")
    args = ["metadata", "--format-version=1", "--frozen", f"--filter-platform={cargo['target']}"]
    if no_defaults:
        args.append("--no-default-features")
    if features == "all":
        args.append("--all-features")
    elif isinstance(features, list) and all(isinstance(f, str) and f.strip() for f in features):
        if not features and not no_defaults and target_dir is None:
            return
        args.extend(f"--features={f}" for f in features)
    else:
        raise ValueError("Invalid cargo.features")
    binary = which("cargo")
    if not binary:
        raise FileNotFoundError("Cargo required to validate Rust features")
    async with async_process(
        root, Path(binary).absolute(), *args, env=_environment(target_dir), capture=True
    ) as proc:
        output, _ = await proc.communicate()
        if proc.returncode:
            raise RuntimeError("Cargo feature selection failed")
        if target_dir is not None:
            _check_workspace(root, sources, target_dir, output)


@dataclass(frozen=True, slots=True)
class RustProducer:
    """Supply as SemanticWorkspace.produce only for trusted projects and local tools."""

    analyzer: Path
    node: Path
    decoder_root: Path
    target_dir: Path | None = None

    def __call__(self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        if cancel.is_set():
            return {}
        if snapshot.provider != "rust-analyzer" or "Cargo.toml" not in sources:
            raise ValueError("Expected a declared Cargo project and rust-analyzer snapshot")
        if (snapshot.root / "Cargo.toml").read_bytes() != sources["Cargo.toml"]:
            raise ValueError("Cargo manifest changed before analysis")
        if (
            not self.analyzer.is_absolute()
            or not self.node.is_absolute()
            or not self.decoder_root.is_absolute()
        ):
            raise ValueError("Rust producer requires absolute tool paths")
        try:
            return asyncio.run(cancellable(self._collect(snapshot, sources, cancel), cancel)) or {}
        except TimeoutError as error:
            raise TimeoutError("Rust producer timed out") from error

    async def _export(self, snap: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            config, scip, decoded = (
                folder / "config.json",
                folder / "index.scip",
                folder / "index.json",
            )
            config.write_text(snap.build, encoding="utf-8")
            async with async_process(
                snap.root,
                self.analyzer,
                "scip",
                ".",
                "--output",
                str(scip),
                "--config-path",
                str(config),
                env=_environment(self.target_dir),
            ) as export:
                await export.wait()
            if cancel.is_set():
                return {}
            async with async_process(
                self.decoder_root,
                self.node,
                "--input-type=module",
                "-e",
                _DECODE,
                "--",
                str(scip),
                str(decoded),
                env=_environment(),
            ) as decoder:
                await decoder.wait()
            payload = decoded.read_bytes()
        return load_rust_scip(payload, BatchManifest(snap, hash_source(payload)), sources=sources)

    async def _collect(self, snap: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        options = json.loads(snap.build)
        cargo = options.get("cargo") if isinstance(options, dict) else None
        if (
            not isinstance(cargo, dict)
            or not cargo.get("target")
            or not isinstance(cargo.get("cfgs"), list)
        ):
            raise ValueError("Explicit Rust target and cfgs required")
        # Only analyzer work consumes the deadline. The structural writer is independent.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 180
        async with asyncio.timeout_at(deadline):
            await _check_features(snap.root, cargo, sources, self.target_dir)
            uses = await self._export(snap, sources, cancel)
        if cancel.is_set():
            return {}
        remaining = deadline - loop.time()
        sites = await _await_sites(snap, sources)
        owners = {
            file: {owner for offset, owner in positions.items() if (file, offset) in uses}
            for file, positions in sites.items()
        }
        selected: Batch = {
            (file, offset): () for file, positions in sites.items() for offset in positions
        }
        active = {file: positions for file, positions in owners.items() if positions}
        if not active or cancel.is_set():
            return selected
        async with (
            asyncio.timeout(remaining),
            async_process(
                snap.root, self.analyzer, lsp=True, env=_environment(self.target_dir)
            ) as proc,
        ):
            reports = await hierarchy(proc, snap.root, options, sources, active)
        for file, (groups, inactive) in reports.items():
            for offset, point in sites[file].items():
                if cancel.is_set():
                    return {}
                owner, edges = groups.get(point, (None, []))
                selected[file, offset] = tuple(
                    rust_call(f, snap, sources, owner=owner, outgoing=edges, inactive=inactive)
                    for f in uses.get((file, offset), ())
                )
        return selected
