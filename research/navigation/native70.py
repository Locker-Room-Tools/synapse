"""Cross-check Rust SCIP documents against rustc and replay the installed path contract."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from research.navigation import native44
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route
from research.navigation.native51 import visible
from research.navigation.native65 import withheld
from synapse.core.indexing import index_workspace
from synapse.core.semantics import Snapshot, load_rust_scip, rust
from synapse.core.watch import project_workspace, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

MANIFEST = """[package]
name = "membership"
version = "0.1.0"
edition = "2021"

[features]
default = []
extra = []
"""
ENABLED = MANIFEST.replace("default = []", 'default = ["extra"]')
FILES = {
    "lib.rs": """pub mod empty;
pub mod quiet;
pub mod leaf;
#[cfg(feature = "extra")]
pub mod extra;
#[cfg(test)]
mod tests;
include!("included.rs");
pub fn entry() -> u32 { leaf::answer() }
""",
    "leaf.rs": "pub fn answer() -> u32 { 42 }",
    "empty.rs": "",
    "quiet.rs": "pub fn quiet_value() -> u32 { 7 }",
    "extra.rs": "pub fn optional_call() -> u32 { crate::leaf::answer() }",
    "unused.rs": "pub fn orphan_call() -> u32 { crate::leaf::answer() }",
    "tests.rs": "pub fn test_call() -> u32 { crate::leaf::answer() }",
    "included.rs": "pub fn included_call() -> u32 { crate::leaf::answer() }",
}


def compiler(root: Path, enabled: bool) -> set[str]:
    with TemporaryDirectory() as tmp:
        output = Path(tmp)
        deps = output / "library.d"
        subprocess.run(
            [
                "cargo",
                "rustc",
                "--lib",
                "--frozen",
                "--target",
                native44.HOST,
                "--",
                f"--emit=dep-info={deps}",
            ],
            cwd=root,
            check=True,
            timeout=30,
            env=dict(os.environ, CARGO_TARGET_DIR=tmp),
        )
        files = set(deps.read_text().splitlines()[0].split(": ", 1)[1].split())
        lib = output / native44.HOST / "debug/libmembership.rlib"
        probe = output / "probe"
        body = "assert_eq!(membership::included_call(), 42);"
        if enabled:
            body += "assert_eq!(membership::extra::optional_call(), 42);"
        subprocess.run(
            ["rustc", "-", "--extern", f"membership={lib}", "-o", probe],
            cwd=root,
            input="fn main() {" + body + "}",
            text=True,
            check=True,
            timeout=30,
        )
        subprocess.run([probe], cwd=root, check=True, timeout=10)
        return files


def compare(root: Path, enabled: bool) -> None:
    save(root / "Cargo.toml", ENABLED if enabled else MANIFEST)
    selected = compiler(root, enabled)
    expected = {"src/lib.rs", "src/empty.rs", "src/quiet.rs", "src/leaf.rs", "src/included.rs"}
    if enabled:
        expected.add("src/extra.rs")
    assert selected == expected, selected
    with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)):
        host = project_workspace(root)
    assert host
    build, inputs = host._inputs()
    config = json.loads(build)
    cargo = config["cargo"]
    assert cargo["target"] == native44.HOST and cargo["cfgs"] == ["debug_assertions"]
    assert not (
        cargo["features"]
        or cargo["noDefaultFeatures"]
        or cargo["allTargets"]
        or config["cfg"]["setTest"]
    )
    assert {f"src/{name}" for name in FILES} <= inputs.keys()
    snap = Snapshot.capture(
        root,
        inputs,
        provider="rust-analyzer",
        version=host._version,
        build=build,
        generation=str(enabled),
    )
    with patch.object(rust, "load_rust_scip", wraps=load_rust_scip) as load:
        batch = host._produce(snap, inputs, Event())
    assert isinstance(batch, dict)
    assert host._inputs() == (build, inputs)
    load.assert_called_once()
    raw = json.loads(load.call_args.args[0])
    documents = {d["relativePath"] for d in raw["documents"]}
    print(root.name, enabled, "rustc", sorted(selected), "SCIP", sorted(documents))
    assert documents == selected - {"src/included.rs"}


async def exercise(root: Path, python: Path) -> None:
    manifest = root / "Cargo.toml"
    async with session(python, root, root, True) as client:
        names = [
            "entry",
            "answer",
            "optional_call",
            "quiet_value",
            "orphan_call",
            "included_call",
            "test_call",
        ]
        ids = orient_handles(await call(client, None, terms=names))
        handles = {name: key for (name, _, _), key in ids.items()}
        entry, answer, optional, quiet, orphan, included, test = (handles[name] for name in names)
        generations = set()

        async def verify(enabled: bool) -> None:
            current = await route(client, [entry, answer], [9])
            assert current not in generations
            generations.add(current)
            for caller in [quiet, orphan, included, test]:
                reply = await withheld(client, [caller, answer], current)
                assert "outside_build" not in json.loads(reply)["coverage"]
            if enabled:
                assert await route(client, [optional, answer], [1]) == current
            else:
                await withheld(client, [optional, answer], current)
            await visible(client, orphan, "leaf::answer()")
            await visible(client, included, "leaf::answer()")
            await visible(client, optional, "leaf::answer()")

        await verify(False)
        save(manifest, ENABLED)
        await verify(True)
        save(manifest, ENABLED.replace('["extra"]', '["missing"]'))
        await withheld(client, [optional, answer])
        result = await asyncio.to_thread(
            subprocess.run,
            ["cargo", "metadata", "--frozen", "--format-version=1"],
            cwd=root,
            capture_output=True,
            timeout=30,
        )
        assert result.returncode and b"missing" in result.stderr, result
        await visible(client, optional, "leaf::answer()")
        await withheld(client, [entry, answer])
        save(manifest, MANIFEST)
        await verify(False)
        print(root.name, "installed generations", len(generations))


async def run(build: Path, base: Path) -> None:
    cache = build.parent
    rust_src = native44.prepare(cache, base)
    for name, state, home in (
        ("absent", "missing sources", "cycle43/complete"),
        ("original", "incomplete metadata", "cycle09/cargo"),
        ("minus", "incomplete metadata", "cycle43/minus"),
        ("complete", "ready", "cycle43/complete"),
    ):
        if name == "original":
            (base / "toolchain/lib/rustlib/src").symlink_to(rust_src, target_is_directory=True)
        os.environ["CARGO_HOME"] = str(cache / home)
        assert native44.check(base) == state
        root = base / name
        (root / "src").mkdir(parents=True)
        for file, body in FILES.items():
            (root / "src" / file).write_text(body)
        (root / "Cargo.toml").write_text(MANIFEST)
        subprocess.run(
            ["cargo", "generate-lockfile", "--offline"], cwd=root, check=True, timeout=30
        )
        assert not index_workspace(root).failed_files
        for enabled in (True, False):
            await asyncio.to_thread(compare, root, enabled)
        try:
            await exercise(root, build / "venv/bin/python")
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)
        assert {file: (root / "src" / file).read_text() for file in FILES} == FILES


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
