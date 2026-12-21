"""Verify brokered TypeScript discovery against disk tsc and the installed helper contract."""

import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from research.navigation.inputs40 import MANIFEST
from research.navigation.inputs41 import Capture, Inputs, Project, discover
from research.navigation.native25 import save
from research.navigation.native38 import BAD, CLIENT, CONFIG, IMPORT, PACKAGE, TYPES
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path
from synapse.core.semantics import TypeScriptCalls
from synapse.core.watch import SemanticWorkspace
from synapse.core.watch.project import _inputs
from synapse.core.workspace import db_path


def compare(
    query: TypeScriptCalls, root: Path, capture: Capture, label: str, *, large: bool = False
) -> None:
    report = capture.report
    disk = subprocess.run(
        [
            query.node,
            query.compiler.with_name("tsc.js"),
            "-p",
            ".",
            "--noEmit",
            "--pretty",
            "false",
            "--listFiles",
        ],
        cwd=root,
        text=True,
        capture_output=True,
        timeout=30,
    )
    files = sorted(
        line.removeprefix(str(root) + "/")
        for line in disk.stdout.splitlines()
        if line.startswith(str(root) + "/") and line.endswith((".ts", ".cts", ".mts"))
    )
    codes = sorted(map(int, re.findall(r"error TS(\d+):", disk.stdout)))
    assert files and files == report["selected"], (label, files, report)
    assert bool(disk.returncode) == bool(codes) and codes == sorted(report["diagnostics"]), (
        disk.stdout[-500:]
    )
    try:
        whole = _inputs(root, MANIFEST)
    except ValueError as exc:
        assert large and "capture limit" in str(exc)
    else:
        assert not large
        output = subprocess.run(
            [query.node, query.helper, query.compiler],
            input=query.request(root, {n: b.decode() for n, b in whole.items()}),
            capture_output=True,
            timeout=30,
        )
        if "error" in report["result"]:
            reason = report["result"]["error"]
            assert output.returncode and f"Error: {reason}".encode() in output.stderr, output.stderr
        else:
            assert not output.returncode and json.loads(output.stdout) == report["result"]
    print(
        label,
        len(capture.sources),
        sum(map(len, capture.sources.values())),
        files,
        codes,
        report["result"].get("error", "accepted"),
    )


def bundler(other: Path) -> None:
    for folder in ("app", "math", "empty"):
        (other / folder).mkdir(parents=True)
    (other / MANIFEST).write_text('{"extends":"./options.json","files":["app/report.ts"]}')
    (other / "options.json").write_text(
        json.dumps(
            {
                "compilerOptions": {
                    "module": "ESNext",
                    "moduleResolution": "bundler",
                    "strict": True,
                    "types": [],
                    "paths": {"@calc": ["./math/sum.ts"]},
                }
            }
        )
    )
    (other / "app/report.ts").write_text(
        'import { sum } from "@calc";\nexport function render() { return sum(3); }\n'
    )
    (other / "math/sum.ts").write_text(
        'import { twice } from "./scale";\nexport function sum(x: number) { return twice(x); }\n'
    )
    (other / "math/scale.ts").write_text("export function twice(n: number) { return 2 * n; }\n")
    (other / "excluded.ts").write_text('const broken: number = "unused";')


def exercise(base: Path, modules: Path) -> None:
    node = shutil.which("node")
    assert node
    query = TypeScriptCalls(
        Path(node).resolve(),
        Path("backends/typescript/calls.cjs").resolve(),
        modules / "typescript/lib/typescript.js",
    )

    def live(root: Path, chain: list[tuple[str, str]], *, large: bool = False) -> None:
        assert not index_workspace(root).failed_files
        index = SymbolIndex(db_path(root), read_only=True)
        with index.read_session() as reads:
            handles = [
                symbol_handle(
                    next(s.id for s in reads.list_symbols_for_file(file) if s.name == name)
                )
                for file, name in chain
            ]
        request = InspectRequest((handles[0], handles[-1]), mode="path", focus="source")
        with ThreadPoolExecutor(max_workers=1) as pool:
            inputs = Inputs(root, pool, query)
            host = SemanticWorkspace(
                root, provider="TypeScript", version=query.VERSION, inputs=inputs, produce=query
            )

            def page() -> dict[str, object]:
                return dict(
                    json.loads(
                        inspect_backend_path(index, request, workspace_root=root, workspace=host)
                    )
                )

            def ready(label: str) -> str:
                deadline = monotonic() + 40
                while not (snap := host.current()):
                    assert monotonic() < deadline, host.error
                    sleep(0.03)
                assert inputs.job
                before = inputs.attempts
                compare(query, root, inputs.job.result(), label, large=large)
                result = page()
                nodes = result.get("nodes")
                assert result["status"] == "found" and isinstance(nodes, list), result
                assert [n["h"] for n in nodes] == handles
                assert host.current() == snap and inputs.attempts == before
                return snap.generation

            with host.watch(events=False):
                generation = ready(root.name)
                if not large:
                    return
                alternate = root / "node_modules" / PACKAGE / "types/alternate.d.cts"
                alternate.write_bytes(b"\xff")
                assert (active := host.current()) and active.generation == generation
                meta = alternate.parent.parent / "package.json"
                save(
                    meta,
                    meta.read_text().replace(
                        "./types/sourcemap-codec.d.cts", "./types/alternate.d.cts"
                    ),
                )
                assert page()["status"] == "unavailable"
                deadline = monotonic() + 35
                while "utf-8" not in (host.error or ""):
                    assert monotonic() < deadline, host.error
                    sleep(0.04)
                attempts = inputs.attempts
                for _ in range(10):
                    assert page()["status"] == "unavailable"
                    sleep(0.1)
                assert inputs.attempts == attempts == 2
                save(alternate, TYPES)
                assert ready("selected bytes repaired") != generation
                assert inputs.attempts == 3
                print("unused invalid bytes ignored, selected bytes rejected, ten reads, recovered")

    root = base / "small"
    (root / "src").mkdir(parents=True)
    (root / MANIFEST).write_text(CONFIG)
    (root / CLIENT).write_text(IMPORT)
    (root / "package.json").write_text('{"type":"commonjs"}')
    codec = root / "node_modules" / PACKAGE
    shutil.copytree(modules / PACKAGE, codec)
    local = [(CLIENT, "entry"), (CLIENT, "total")]
    live(root, local)

    def verify(label: str, error: str = "") -> Capture:
        capture = discover(query, Project.scan(root))
        compare(query, root, capture, label)
        assert capture.report["result"].get("error", "") == error
        return capture

    boundary = root / "src/package.json"
    boundary.write_text('{"type":"module"}')
    esm = verify("nearer manifest")
    assert "package.json" in esm.sources and any(name.endswith(".d.mts") for name in esm.sources)
    boundary.unlink()
    extra = root / "src/extra.ts"
    extra.write_text('const broken: number = "unused";')
    verify("new program file", "Unchecked project 2322")
    extra.unlink()
    implementation = codec / "types/range-mappings.cts"
    implementation.write_bytes(implementation.with_name("range-mappings.d.cts").read_bytes())
    verify("implementation", "Expected package declarations")
    implementation.unlink()
    near = root / "src/node_modules" / PACKAGE
    near.mkdir(parents=True)
    (near / "package.json").write_text('{"types":"./index.d.ts"}')
    (near / "index.d.ts").write_text(BAD)
    verify("nearer conflicting", "Unchecked project 2345")
    (near / "index.d.ts").write_text(TYPES)
    verify("nearer repaired")
    shutil.rmtree(root / "src/node_modules")
    codec.rename(base / "stash")
    verify("removed", "Uncaptured module")
    (base / "stash").rename(codec)
    restored = verify("restored")
    unused = codec / "types/unused.d.cts"
    unused.write_bytes(b"\xff")
    try:
        for raw in _inputs(root, MANIFEST).values():
            raw.decode()
    except UnicodeDecodeError:
        assert discover(query, Project.scan(root)) == restored
    else:
        raise AssertionError("Expected whole-tree decoding failure")
    unused.unlink()
    print("unused invalid dependency rejected by whole-tree decoding only")

    large = base / "materialized"
    shutil.copytree(root, large, ignore=shutil.ignore_patterns("node_modules"))
    shutil.copytree(modules, large / "node_modules")
    (large / "node_modules" / PACKAGE / "types/alternate.d.cts").write_text(TYPES)
    live(large, local, large=True)

    other = base / "bundler"
    bundler(other)
    live(other, [("app/report.ts", "render"), ("math/sum.ts", "sum"), ("math/scale.ts", "twice")])


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ, SYNAPSE_DATA_DIR=str(base / "data"), SYNAPSE_NO_IGNORE_BOOTSTRAP="1"
        ):
            exercise(base / "project", Path(sys.argv[1]).resolve() / "cycle31/tools/node_modules")
