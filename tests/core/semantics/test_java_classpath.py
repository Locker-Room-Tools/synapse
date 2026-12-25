"""Ordered dependency identity and real javac path withdrawal."""

import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.semantics import JavacCalls, Snapshot
from synapse.core.watch import SemanticWorkspace, javac_workspace
from synapse.core.workspace import db_file_path


def test_ordered_capture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "App.java").write_text("class App {}")
    a, b = root / "a.jar", root / "b.jar"
    a.write_bytes(b"first")
    b.write_bytes(b"other")
    query = JavacCalls(
        root, Path(sys.executable).resolve(), b"helper", ("App.java",), classpath=(a, b)
    )
    build, sources = query.inputs()
    assert replace(query, classpath=(b, a)).inputs()[0] != build
    assert (
        replace(query, classpath=(a,)).inputs()
        == replace(query, dependency=a, classpath=()).inputs()
    )
    snap = Snapshot.capture(
        root, sources, provider="javac", version="25", build=build, generation="one"
    )
    with patch("synapse.core.semantics.java.run_helper") as run:
        for path in (a, b):
            original = path.read_bytes()
            path.write_bytes(b"newer")
            with pytest.raises(ValueError, match="changed"):
                query.export(snap, sources, Event())
            path.write_bytes(original)
        with pytest.raises(ValueError, match="not both"):
            replace(query, dependency=a)
        with pytest.raises(ValueError, match="unique"):
            replace(query, classpath=(a, a))
        for bad in (Path("relative.jar"), root, root / "missing.jar"):
            with pytest.raises((ValueError, OSError)):
                replace(query, classpath=(a, bad)).inputs()
        run.assert_not_called()


def _install(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.utime(tmp, (1700000000, 1700000000))
    tmp.replace(path)


@pytest.mark.skipif(not os.getenv("SYNAPSE_TEST_JDK_BIN"), reason="requires an explicit JDK")
def test_real_classpath(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    jdk = Path(os.environ["SYNAPSE_TEST_JDK_BIN"]).resolve(strict=True)
    work = tmp_path.resolve()
    root = work / "project"
    root.mkdir()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))

    def compile_java(source: Path) -> None:
        subprocess.run(
            [jdk / "javac", "-proc:none", "-d", work, source],
            env={"HOME": str(work), "PATH": str(jdk)},
            cwd=work,
            check=True,
            timeout=30,
        )

    compile_java(Path(__file__).resolve().parents[3] / "backends/java/SynapseJavac.java")
    left, right = work / "left/lib.jar", work / "right/lib.jar"
    for path in (left, right):
        path.parent.mkdir()
    versions = []
    for kind in ("CharSequence", "java.io.Serializable", "String"):
        src = work / "Input.java"
        src.write_text(f'class Input {{ static {kind} VALUE = "x"; }}')
        compile_java(src)
        data = (work / "Input.class").read_bytes()
        with ZipFile(work / "version.jar", "w") as jar:
            jar.writestr(ZipInfo("Input.class"), data)
            jar.comment = b" " * (1024 - len(data))
        versions.append((work / "version.jar").read_bytes())
    assert len({len(data) for data in versions}) == 1
    _install(left, versions[0])
    _install(right, versions[1])
    support = work / "support.jar"
    src = work / "Support.java"
    src.write_text("class Support { static final int N = 1; }")
    compile_java(src)
    with ZipFile(support, "w") as jar:
        jar.write(work / "Support.class", "Support.class")
    source = root / "App.java"
    source.write_text("""class App {
    static int quote() { return Rates.price(Input.VALUE) + Support.N; }
}
class Rates {
    static int price(CharSequence x) { return 1; }
    static int price(java.io.Serializable x) { return 2; }
}
""")
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_file_path(root), read_only=True)
    with index.read_session() as reads:
        handles = {
            s.start_line: symbol_handle(s.id) for s in reads.list_symbols_for_file("App.java")
        }

    def monitor(*paths: Path) -> SemanticWorkspace:
        return javac_workspace(
            root,
            java=jdk / "java",
            helper=work / "SynapseJavac.class",
            sources=("App.java",),
            classpath=(*paths, support),
        )

    def route(line: int) -> dict[str, Any]:
        req = InspectRequest((handles[2], handles[line]), mode="path", focus="source")
        page: dict[str, Any] = json.loads(
            inspect_symbols(index, req, workspace_root=root, workspace=host)
        )
        return page

    def withdrawn() -> None:
        assert host.calls() is None
        for line in (5, 6):
            page = route(line)
            assert page["status"] in ("unavailable", "stale")
            assert not {"src", "nodes", "hops"}.intersection(page)

    def verified(line: int) -> Snapshot:
        deadline = monotonic() + 30
        while not (snap := host.current()):
            assert monotonic() < deadline, host.error
            sleep(0.02)
        page = route(line)
        assert page["status"] == "found" and page["coverage"]["generation"] == snap.generation, page
        assert [h["res"] for h in page["hops"]] == ["backend"]
        assert route(11 - line)["status"] == "not-found"
        return snap

    def failed() -> None:
        withdrawn()
        deadline = monotonic() + 30
        while not host.error:
            assert monotonic() < deadline
            sleep(0.02)
        assert host.failure_reason == "analysis-failed"
        withdrawn()

    host = monitor(right, left)
    with host.watch(events=False):
        reverse = verified(6)
    assert host.current() is None
    host = monitor(left, right)
    with host.watch(events=False):
        initial = verified(5)
        assert reverse.hashes == initial.hashes and reverse.build != initial.build
        _install(right, versions[2])
        withdrawn()
        shadowed = verified(5)
        assert shadowed.build != initial.build and shadowed.generation != initial.generation
        _install(left, versions[1])
        withdrawn()
        changed = verified(6)
        assert changed.hashes == initial.hashes and changed.generation != shadowed.generation
        _install(left, versions[2])
        failed()
        assert host.error and "compiler.err.ref.ambiguous" in host.error
        _install(left, versions[0])
        assert verified(5).generation != initial.generation
        with ZipFile(right, "a") as jar:
            jar.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\nClass-Path: other.jar\n")
        failed()
        _install(right, versions[1])
        restored = verified(5)
        assert restored.build == initial.build and restored.generation != initial.generation
        duplicate = work / "duplicate.jar"
        duplicate.write_bytes(versions[1])
        with ZipFile(duplicate, "a") as jar, pytest.warns(UserWarning, match="Duplicate"):
            jar.writestr("Input.class", jar.read("Input.class"))
        _install(right, duplicate.read_bytes())
        failed()
        _install(right, versions[1])
        assert verified(5).generation != restored.generation
        _install(right, b"not a zip")
        failed()
