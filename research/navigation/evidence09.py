"""Exercise one local binding check on normalized SCIP and direct Roslyn evidence."""

import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from research.navigation.rust09 import Row, corpus
from synapse.core.index import hash_source
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path


def snapshot(root: Path, provider: str, build: str, sources: dict[str, bytes]) -> str:
    files = sorted((name, hash_source(raw)) for name, raw in sources.items())
    return hash_source(json.dumps([str(root.resolve()), provider, build, files]).encode())


def bind(
    db: sqlite3.Connection, sources: dict[str, bytes], expected: str, generation: str, fact: Row
) -> tuple[str, str | None]:
    """Bind a location only. Call proof and build membership are separate checks."""
    if generation != expected:
        return "stale", None
    if not fact["targets"]:
        return "unavailable", None
    if len(fact["targets"]) != 1:
        return "ambiguous", None
    target = fact["targets"][0]
    for loc in (fact["site"], target):
        file, start, end = loc["file"], loc["start"], loc["end"]
        data = sources.get(file)
        if (
            data is None
            or not 0 <= start < end <= len(data)
            or data[start:end] != loc["name"].encode()
        ):
            return "invalid", None
        if db.execute("SELECT content_hash FROM files WHERE path=?", (file,)).fetchone() != (
            hash_source(data),
        ):
            return "stale", None
    handles = db.execute(
        """SELECT handle FROM symbols
           WHERE file_path=? AND name=? AND start_byte<=? AND end_byte>=?""",
        (target["file"], target["name"], target["start"], target["end"]),
    ).fetchall()
    if not handles:
        return "unavailable", None
    if len(handles) != 1:
        return "ambiguous", None
    return fact["role"], handles[0][0]


def token(
    sources: dict[str, bytes], starts: dict[str, list[int]], file: str, line: int, col: int
) -> Row:
    # shortcut: the decoded pilot contains ASCII names and only start positions.
    # Use original SCIP end positions before testing arbitrary identifiers.
    start = starts[file][line - 1] + col - 1
    match = re.compile(rb"(?:r#)?\w+").match(sources[file], start)
    assert match
    return dict(file=file, start=start, end=match.end(), name=match[0].decode())


def check_batch(base: Path) -> None:
    for name, root, facts, _ in corpus(base):
        sources = {
            p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "src").rglob("*.rs")
        }
        # The historical export has no generation stamp. Replay only on the frozen input.
        generation = snapshot(root, "rust-analyzer 1.92.0", "thin", sources)
        targets = {
            tuple(k): v for k, v in json.loads((base / "batch" / f"{name}.targets").read_text())
        }
        starts = {
            f: [0, *(m.end() for m in re.finditer(rb"\n", raw))] for f, raw in sources.items()
        }

        with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
            for site, (_, target) in facts.items():
                ((symbol, defs),) = targets[site]
                fact = dict(
                    role="declaration",
                    site=token(sources, starts, *site),
                    display=symbol,
                    targets=[token(sources, starts, *d) for d in defs],
                )
                assert bind(db, sources, generation, generation, fact) == (
                    "declaration",
                    target["handle"],
                )
        print(name, len(facts))


LIBRARY = """interface IService { int Run(int x); }
class Service : IService { public int Run(int x) => x; public int Run(string s) => 0; }
static class Factories {
    public static IService Create() => new Service();
    public static T Id<T>(T arg) => arg;
}
"""
CALLER = """class Demo {
    int Invoke() {
        var a = Factories.Create();
        var b = Factories.Id(new Service());
        /* 🌍 */ return a.Run(1) + b.Run("ok");
    }
}
"""


def points(helper: Path) -> None:
    with (
        TemporaryDirectory() as temp,
        subprocess.Popen(
            ["dotnet", str(helper)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as proc,
    ):
        assert proc.stdin and proc.stdout
        root = Path(temp)
        sources = {"library.cs": LIBRARY.encode(), "caller.cs": CALLER.encode()}
        for name, data in sources.items():
            (root / name).write_bytes(data)
        assert not index_workspace(root).failed_files
        positions = [m.start() for m in re.finditer(rb"Run", sources["caller.cs"])]
        times = []
        previous = ""
        original: Row = {}
        for i in range(13):
            start = perf_counter()
            if i == 12:
                sources["library.cs"] = LIBRARY.replace(
                    "IService Create", "Service Create"
                ).encode()
                (root / "library.cs").write_bytes(sources["library.cs"])
                assert not index_workspace(root).failed_files
            request = dict(sources={k: v.decode() for k, v in sources.items()}, positions=positions)
            print(json.dumps(request), file=proc.stdin, flush=True)
            result = json.loads(proc.stdout.readline())
            assert not result["missing"]
            generation = snapshot(root, result["provider"], "net11.0", sources)
            with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
                if i == 12:
                    assert bind(db, sources, generation, previous, original)[0] == "stale"
                for fact in result["facts"]:
                    role, handle = bind(db, sources, generation, generation, fact)
                    assert role == fact["role"] and handle
            expected = [("type", "Service"), ("declaration", "Service.Run(string)")]
            first = (
                [("type", "Service"), ("declaration", "Service.Run(int)")]
                if i == 12
                else [
                    ("type", "IService"),
                    ("declaration", "IService.Run(int)"),
                    ("candidate", "Service.Run(int)"),
                ]
            )
            assert [(f["role"], f["display"]) for f in result["facts"]] == first + expected
            original = result["facts"][1]
            previous = generation
            times.append((perf_counter() - start) * 1000)
        print(
            result["provider"],
            "first, warm median, edit (ms)",
            times[0],
            median(times[1:-1]),
            times[-1],
        )
        proc.stdin.close()
        assert proc.wait(timeout=10) == 0


if __name__ == "__main__":
    points(Path(sys.argv[1]))
