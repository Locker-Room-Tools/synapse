"""Contrast Pyright's package evidence and CPython calls on the cycle 49 wheel."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from synapse.core.semantics import Snapshot, pyright
from synapse.core.semantics.lsp import Lsp, Row

type Location = tuple[str, pyright.Span]
type Observation = tuple[Location, list[Location], list[pyright.Span]]

CLIENT = "pkg/sub/client.py"
PARENT = "pkg/__init__.py"
CHILD = "pkg/sub/__init__.py"
CLI = "idna/cli.py"
PROFILE = """from idna import cli
from types import FrameType
def record(frame: FrameType, event: str, arg: object) -> None:
    caller = frame.f_back
    if (event == "call" and caller and caller.f_code is cli._convert_one.__code__
            and frame.f_globals.get("__name__") == "idna.core"):
        print(caller.f_lineno, frame.f_code.co_firstlineno)
sys.setprofile(record)
for mode in ("decode", "encode"):
    assert cli._convert_one("example", mode, False)
sys.setprofile(None)
"""


def runtime(root: Path, code: str) -> list[str]:
    return subprocess.check_output(
        [sys.executable, "-I", "-B", "-S", "-c", "import sys\nsys.path.insert(0, '.')\n" + code],
        cwd=root,
        text=True,
    ).splitlines()


def dependencies(query: pyright.PyrightCalls, root: Path, file: str) -> list[str]:
    output = subprocess.check_output(
        [
            query.node,
            query.server.parent / "index.js",
            "--dependencies",
            "--verbose",
            "--pythonpath",
            sys.executable,
            "--project",
            root,
        ],
        cwd=root,
        text=True,
        timeout=30,
    )
    section = output.split(f"\n{file}\n Imports")[1].split(" Imported by")[0]
    prefix = root.as_uri() + "/"
    return [
        s.strip().removeprefix(prefix) for s in section.splitlines() if s.strip().startswith(prefix)
    ]


async def observe(client: Lsp, uri: str, file: str) -> list[Observation]:
    line, owner, calls = (
        (11, 80, [(25, 84, 18), (33, 86, 18)]) if file == CLI else (2, 3, [(15, 3, 18)])
    )
    prefix = uri.removesuffix(file)

    async def request(method: str, row: int, column: int) -> list[Row]:
        params = pyright._position(uri, (row, column))
        if method == "references":
            params["context"] = {"includeDeclaration": True}
        return await client.request("textDocument/" + method, params) or []

    for column in (5, 6):
        assert not await request("definition", line, column)
    (item,) = await request("prepareCallHierarchy", owner, 4)
    edges = await client.request("callHierarchy/outgoingCalls", dict(item=item))
    observations = []
    for token, row, col in calls:
        (dest,) = [
            edge["to"]
            for edge in edges
            for site in edge["fromRanges"]
            if pyright._span(site)[:2] == (row, col)
        ]
        destination = (dest["uri"].removeprefix(prefix), pyright._span(dest["selectionRange"]))
        (definition,) = await request("definition", line, token)
        assert (
            definition["uri"].removeprefix(prefix),
            pyright._span(definition["range"]),
        ) == destination
        refs = sorted(
            (r["uri"].removeprefix(prefix), pyright._span(r["range"]))
            for r in await request("references", line, token)
        )
        highlights = sorted(
            pyright._span(r["range"]) for r in await request("documentHighlight", row, col)
        )
        assert any(p[:2] == (line, token) for p in highlights)
        initializers = {path for path, _ in refs if "__init__" in path}
        if file == CLI:
            assert initializers == {"idna/__init__.py"}
        print(file, row + 1, destination, sorted(initializers))
        observations.append((destination, refs, highlights))
    return observations


def analyze(query: pyright.PyrightCalls, root: Path, file: str) -> list[Observation]:
    sources = {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.suffix in (".py", ".pyi") or p.name == "pyrightconfig.json"
    }
    snapshot = Snapshot.capture(
        root,
        sources,
        provider="Pyright",
        version=query.VERSION,
        build=sys.executable,
        generation="fixture",
    )
    original = pyright._calls
    observations: list[Observation] = []

    async def capture(
        client: Lsp, snap: Snapshot, docs: dict[str, pyright._Document]
    ) -> pyright.Batch:
        batch = await original(client, snap, docs)
        uri = next(u for u in docs if u.endswith("/" + file))
        observations.extend(await observe(client, uri, file))
        return batch

    with patch.object(pyright, "_calls", capture):
        batch = query(snapshot, sources, Event())
    offsets = [
        sources[file].index(token)
        for token in ([b"decode(domain", b"encode(domain"] if file == CLI else [b"pick()"])
    ]
    assert all(batch[file, offset] == () for offset in offsets)
    if file == CLI:
        assert len(batch) == 175 and sum(bool(v) for v in batch.values()) == 54
    return observations


def compare(query: pyright.PyrightCalls, root: Path) -> None:
    (root / "pkg/sub").mkdir(parents=True)
    (root / "pyrightconfig.json").write_text(
        json.dumps(dict(pythonVersion="3.14", typeCheckingMode="basic"))
    )
    (root / "pkg/core.py").write_text(
        "def pick() -> int: return 11\ndef other() -> int: return 22\n"
    )
    (root / PARENT).write_text("from .core import pick\nouter = 0\n")
    (root / "pkg/bridge.py").write_text("from .core import other as via\n")
    (root / CHILD).write_text("from ..bridge import via as pick\ninner = 0\n")
    stub = root / (CHILD + "i")
    caller = root / CLIENT
    code = "from pkg.sub.client import run\nprint(run())"
    results = []
    for dots, expected in [(". ", "22"), ("..", "11")]:
        line = f"from {dots} import pick\n"
        source = "from . import inner\nfrom .. import outer\n" + line + "def run(): return pick()\n"
        caller.write_text(source)
        assert runtime(root, code) == [expected]
        without = analyze(query, root, CLIENT)
        stub.write_text('from ..core import pick\ninner: int\n__all__ = ["pick", "inner"]\n')
        assert runtime(root, code) == [expected]
        imports = dependencies(query, root, CLIENT)
        assert set(imports) == {PARENT, CHILD + "i"}
        current = analyze(query, root, CLIENT)
        assert without[0][0] == ("pkg/core.py", (1, 4, 1, 9) if expected == "22" else (0, 4, 0, 8))
        ((target, refs, _),) = current
        assert target == ("pkg/core.py", (0, 4, 0, 8))
        assert {PARENT, CHILD + "i"} <= {path for path, _ in refs}
        results.append((imports, current))
        caller.write_text(line)
        single = dependencies(query, root, CLIENT)
        assert single == [CHILD + "i" if expected == "22" else PARENT], single
        print(line.strip(), "runtime", expected, "whole", imports, "isolated", single)
        stub.unlink()
    assert results[0] == results[1]


def run(cache: Path, base: Path) -> None:
    node = shutil.which("node")
    assert node
    server = cache / "cycle32/tools/node_modules/pyright/langserver.index.js"
    query = pyright.PyrightCalls(Path(node).resolve(), server)
    real = shutil.copytree(
        cache / "cycle33/real", base / "real", ignore=shutil.ignore_patterns("__pycache__")
    )
    assert runtime(real, PROFILE) == ["85 582", "example", "87 510", "example"]
    assert set(dependencies(query, real, CLI)) == {
        "idna/__init__.py",
        "idna/core.py",
        "idna/package_data.py",
    }
    assert [dest for dest, _, _ in analyze(query, real, CLI)] == [
        ("idna/core.py", (581, 4, 581, 10)),
        ("idna/core.py", (509, 4, 509, 10)),
    ]
    compare(query, base / "fixture")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
