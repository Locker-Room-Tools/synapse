"""Run with python -I against a fresh installation of the supplied wheel."""

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from functools import partial
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import synapse
from synapse.core import navigation
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.semantics import Snapshot
from synapse.core.watch import SemanticWorkspace, javac_workspace
from synapse.core.workspace import db_file_path

HELPER = Path(__file__).with_name("SynapseJavac.java")
CALL = "    static int small(byte b) { /* 📦 */ return Fees.pick(b); }"
FEES = """class Fees {
    static int pick(Byte b) { return b + 90; }
    static int pick(int n) { return n + 4; }
}
"""
type Lookup = Callable[[SymbolIndex, SemanticWorkspace, Snapshot, str, int, int], str]


def check_wheel(wheel: Path) -> None:
    if not sys.flags.isolated or not __debug__:
        raise SystemExit("Use python -I without -O in a fresh wheel environment")
    package = Path(synapse.__file__).resolve().parent
    with ZipFile(wheel) as archive:
        files = {n for n in archive.namelist() if n.startswith("synapse/") and n.endswith(".py")}
        installed = {p.relative_to(package.parent).as_posix() for p in package.rglob("*.py")}
        if (
            not package.is_relative_to(Path(sys.prefix).resolve())
            or files != installed
            or any(archive.read(n) != (package.parent / n).read_bytes() for n in files)
        ):
            raise SystemExit("Installed Synapse Python sources do not match the supplied wheel")
    print(wheel.name, sha256(wheel.read_bytes()).hexdigest())


def verify_overload(jdk: Path, root: Path) -> None:
    out = root.parent / "oracle"
    subprocess.run(
        [jdk / "javac", "-proc:none", "-g:lines", "-d", out, "Cart.java", "Fees.java"],
        cwd=root,
        check=True,
        timeout=30,
    )
    caller, target = (
        subprocess.check_output(
            [jdk / "javap", "-c", "-l", "-s", out / name], text=True, timeout=30
        )
        for name in ("Cart.class", "Fees.class")
    )
    assert "Method Fees.pick:(I)I" in caller
    (method,) = [block for block in target.split("\n\n") if "pick(int)" in block]
    assert "line 3: 0" in method
    print("bytecode: Fees.pick:(I)I at Fees.java:3")


def relations(index: SymbolIndex) -> list[tuple[object, ...]]:
    with index.read_session() as reads:
        return [
            tuple(row) for row in reads.connection.execute("SELECT * FROM relations ORDER BY id")
        ]


def check(
    lookup: Lookup, index: SymbolIndex, host: SemanticWorkspace, request: Snapshot, caller: str
) -> None:
    column = CALL.encode().index(b"pick(") + 1
    assert column != CALL.index("pick(") + 1
    raw = lookup(index, host, request, caller, 2, column)
    print("position", 2, column, raw)
    result = json.loads(raw)
    assert len(raw.encode()) <= 1024 and set(result) == {"h", "file", "line", "source", "truncated"}
    assert (result["file"], result["line"], result["source"]) == (
        "Fees.java",
        3,
        FEES.splitlines()[2],
    )
    assert result["truncated"] is False
    with index.read_session() as reads:
        target = reads.get_symbols_by_handles([result["h"]])[result["h"]]
        assert (target.file_path, target.start_line, target.name) == ("Fees.java", 3, "pick")
    assert json.loads(lookup(index, host, request, caller, 2, column + 1)) == {"gap": "no-evidence"}
    assert host.current() == request
    (host.root / "Fees.java").write_text(FEES.replace("+ 4", "+ 5"))
    assert json.loads(lookup(index, host, request, caller, 2, column)) == {"gap": "stale"}
    print("shifted: no-evidence, changed target: stale")


def run(verify: Callable[[SymbolIndex, SemanticWorkspace, Snapshot, str], None]) -> None:
    jdk = Path(os.environ["JDK_BIN"]).resolve(strict=True)
    with TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        root = work / "project"
        root.mkdir()
        (root / "Cart.java").write_text("class Cart {\n" + CALL + "\n}\n")
        (root / "Fees.java").write_text(FEES)
        os.environ.update(
            SYNAPSE_TRUSTED_WORKSPACE=str(root),
            SYNAPSE_DATA_DIR=str(work / "data"),
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        )
        subprocess.run(
            [jdk / "javac", "-proc:none", "-d", work, HELPER],
            check=True,
            timeout=30,
        )
        verify_overload(jdk, root)
        assert not index_workspace(root).failed_files, "Check the installed Java grammar"
        index = SymbolIndex(db_file_path(root), read_only=True)
        with index.read_session() as reads:
            (caller,) = (
                symbol_handle(s.id)
                for s in reads.list_symbols_for_file("Cart.java")
                if s.name == "small"
            )
        host = javac_workspace(
            root,
            java=jdk / "java",
            helper=work / "SynapseJavac.class",
            sources=("Cart.java", "Fees.java"),
        )
        with host.watch(events=False):
            deadline = time.monotonic() + 30
            while not (request := host.current()):
                if host.error or time.monotonic() >= deadline:
                    raise RuntimeError(host.error or "Timed out waiting for javac publication")
                time.sleep(0.025)
            before = relations(index)
            assert before, "Expected indexed Java relations before lookup"
            verify(index, host, request, caller)
            assert relations(index) == before
            print("relations unchanged")


def installed() -> None:
    lookup: Lookup | None = getattr(navigation, "inspect_java_call_target", None)
    if not callable(lookup):
        raise SystemExit(
            "Missing synapse.core.navigation.inspect_java_call_target in installed wheel"
        )
    print("WHEEL: synapse.core.navigation.inspect_java_call_target")
    run(partial(check, lookup))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    check_wheel(parser.parse_args().wheel)
    installed()
