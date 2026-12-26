"""Acceptance of published Kotlin-to-Java calls through the embedding API."""

import json
import os
import re
import sqlite3
import subprocess
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from hashlib import sha256
from inspect import signature
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

from synapse.core.index import ReadProjections, SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_java_call_target, inspect_kotlin_java_call_target
from synapse.core.semantics import Snapshot
from synapse.core.watch import SemanticWorkspace, kotlin_workspace
from synapse.core.workspace import db_file_path

GRANT = "SYNAPSE_TRUSTED_WORKSPACE"
PACKAGES = ("east", "west")
JAVA = {
    p: (
        f"package {p};\n"
        f"public class Rates {{ public static int price(String s) {{ return {i}; }} }}\n"
    )
    for i, p in enumerate(PACKAGES, 1)
}


def test_signature_and_foreign_publication(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def parameters(fn: Callable[..., str]) -> list[tuple[str, object, object]]:
        return [(p.name, p.kind, p.default) for p in signature(fn).parameters.values()]

    assert parameters(inspect_kotlin_java_call_target) == parameters(inspect_java_call_target)
    root = tmp_path.resolve()
    monkeypatch.setenv(GRANT, str(root))
    snap = Snapshot.capture(
        root,
        {"App.java": b"class App {}"},
        provider="javac",
        version="25",
        build="foreign",
        generation="one",
    )
    host = Mock(spec=SemanticWorkspace, root=root)
    host.current.return_value = snap
    index = Mock(spec=SymbolIndex)
    assert json.loads(inspect_kotlin_java_call_target(index, host, snap, "caller", 2, 51)) == {
        "gap": "stale"
    }
    index.read_session.assert_not_called()
    host.at.assert_not_called()


def ready(host: SemanticWorkspace) -> Snapshot:
    deadline = monotonic() + 45
    while not (snap := host.current()):
        assert monotonic() < deadline, host.error
        sleep(0.1)
    return snap


def check_revocation(
    index: SymbolIndex,
    host: SemanticWorkspace,
    request: Snapshot,
    quote: str,
    column: int,
    *,
    grant_loss: bool,
) -> None:
    session = index.read_session
    revoked = False

    @contextmanager
    def revoke_on_exit() -> Iterator[ReadProjections]:
        nonlocal revoked
        with session() as reads:
            yield reads
        # Withdraw after the pinned read but before the lookup returns.
        assert not revoked
        revoked = True
        if grant_loss:
            del os.environ[GRANT]
        else:
            host.invalidate()

    with patch.dict(os.environ), patch.object(index, "read_session", revoke_on_exit):
        reply = inspect_kotlin_java_call_target(index, host, request, quote, 2, column)
        assert revoked and json.loads(reply) == {"gap": "stale"}
        if grant_loss:
            assert host.calls() is None
            assert json.loads(
                inspect_kotlin_java_call_target(index, host, request, quote, 2, column)
            ) == {"gap": "untrusted"}


def test_live_kotlin_callers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if not os.getenv("SYNAPSE_TEST_KOTLIN_HOME"):
        pytest.skip("requires an explicitly approved Kotlin toolchain")
    work = tmp_path.resolve()
    root = work / "project"
    root.mkdir()
    jdk = Path(os.environ["SYNAPSE_TEST_JDK_BIN"]).resolve(strict=True)
    home = Path(os.environ["SYNAPSE_TEST_KOTLIN_HOME"]).resolve(strict=True)
    plugin = Path(os.environ["SYNAPSE_TEST_KOTLIN_PLUGIN"]).resolve(strict=True)
    monkeypatch.setenv(GRANT, str(root))

    def digest(raw: bytes) -> str:
        return sha256(raw).hexdigest()

    def run(tool: str, *args: Path | str) -> str:
        return subprocess.run(
            [jdk / tool, *args],
            cwd=work,
            text=True,
            stdout=subprocess.PIPE,
            env={"HOME": str(work), "PATH": str(jdk)},
            check=True,
            timeout=45,
        ).stdout

    sources = []
    callers = []
    for package, other in zip(PACKAGES, reversed(PACKAGES), strict=True):
        folder = root / package
        folder.mkdir()
        source = folder / "Rates.java"
        source.write_text(JAVA[package])
        sources.append(source)
        caller = folder / "Parcel.kt"
        caller.write_text(
            f"package {package}\n"
            f"fun quote(s: String): Int = /* 📦 */ {other}.Rates.price(s)\n"
            f"fun local(s: String): Int = /* 📦 */ {package}.Rates.price(s)\n"
            f"class Box {{ fun member(s: String): Int = {package}.Rates.price(s) }}\n"
        )
        callers.append(caller)
    run("javac", "-proc:none", "-g:none", "-classpath", work, "-d", work, *sources)
    archive = work / "rates.jar"
    with ZipFile(archive, "w") as jar:
        for package in PACKAGES:
            name = f"{package}/Rates.class"
            jar.write(work / name, name)
    out = work / "control"
    run(
        "java",
        "-cp",
        home / "lib/*",
        "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
        "-kotlin-home",
        home,
        "-no-stdlib",
        "-no-reflect",
        "-classpath",
        os.pathsep.join(map(str, (archive, home / "lib/kotlin-stdlib.jar"))),
        "-d",
        out,
        *callers,
    )
    names = {"quote": 2, "local": 3}
    bytecode = {}
    for p in PACKAGES:
        code = run("javap", "-c", "-classpath", out, f"{p}.ParcelKt")
        methods = re.split(r"public static final int (\w+)\(", code)
        assert set(methods[1::2]) == set(names), code
        for name, body in zip(methods[1::2], methods[2::2], strict=True):
            (owner,) = re.findall(
                r"invokestatic.*// Method (\w+)/Rates\.price:\(Ljava/lang/String;\)I", body
            )
            bytecode[p, name] = owner
    assert len(bytecode) == 4

    host = kotlin_workspace(
        root,
        java=jdk / "java",
        kotlin_home=home,
        plugin=plugin,
        plugin_sha256=digest(plugin.read_bytes()),
        caller="east/Parcel.kt",
        extra_callers=("west/Parcel.kt",),
        source="east/Rates.java",
        source_sha256=digest(JAVA["east"].encode()),
        extra_sources=(("west/Rates.java", digest(JAVA["west"].encode())),),
        classpath=(archive,),
        origin=archive,
        archive_sha256=digest(archive.read_bytes()),
    )
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_file_path(root), read_only=True)

    def relations() -> list[tuple[object, ...]]:
        with index.read_session() as reads:
            return [
                tuple(r) for r in reads.connection.execute("SELECT * FROM relations ORDER BY id")
            ]

    before = relations()
    (column,) = {
        line.index(b"price") + 1 for path in callers for line in path.read_bytes().splitlines()[1:3]
    }
    with index.read_session() as reads:
        ids = {
            (p, s.name): s.id
            for p in PACKAGES
            for s in reads.list_symbols_for_file(f"{p}/Parcel.kt")
            if s.name in names
        }
        conflict = work / "conflict.db"
        with closing(sqlite3.connect(conflict)) as copy:
            reads.connection.backup(copy)
            with copy:
                changed = copy.execute(
                    """UPDATE relations SET from_symbol_id=?
                    WHERE kind='references' AND from_file_path='east/Parcel.kt'
                    AND start_line=2 AND start_byte_col=? AND from_symbol_id=?""",
                    (ids["east", "local"], column, ids["east", "quote"]),
                )
                assert changed.rowcount == 1
    assert len(set(ids.values())) == 4
    handles = {key: symbol_handle(value) for key, value in ids.items()}
    quote = handles["east", "quote"]

    def answers(request: Snapshot) -> dict[tuple[str, str], str]:
        return {
            key: inspect_kotlin_java_call_target(index, host, request, h, names[key[1]], column)
            for key, h in handles.items()
        }

    with host.watch(events=False):
        snap = ready(host)
        batch = host.calls()
        assert batch and len(batch.incoming) == len(batch.outgoing) == 4
        expected = answers(snap)
        assert json.loads(inspect_java_call_target(index, host, snap, quote, 2, column)) == {
            "gap": "stale"
        }
        assert json.loads(
            inspect_kotlin_java_call_target(
                index, host, replace(snap, provider="javac"), quote, 2, column
            )
        ) == {"gap": "stale"}
        assert json.loads(
            inspect_kotlin_java_call_target(index, host, snap, quote, 2, column + 1)
        ) == {"gap": "no-evidence"}
        with index.read_session() as reads:
            (member,) = [
                symbol_handle(s.id)
                for s in reads.list_symbols_for_file("east/Parcel.kt")
                if s.name == "member"
            ]
        member_col = callers[0].read_bytes().splitlines()[3].index(b"price") + 1
        method = json.loads(expected["east", "quote"])["h"]
        for h, line, col in ((member, 4, member_col), (method, 2, 1)):
            assert json.loads(inspect_kotlin_java_call_target(index, host, snap, h, line, col)) == {
                "gap": "unsupported-site"
            }
        for package in PACKAGES:
            wrong = inspect_kotlin_java_call_target(
                index, host, snap, handles[package, "local"], 2, column
            )
            assert json.loads(wrong) == {"gap": "outside-caller"}
        bad = SymbolIndex(conflict, read_only=True)
        assert json.loads(inspect_kotlin_java_call_target(bad, host, snap, quote, 2, column)) == {
            "gap": "owner-conflict"
        }
        assert host.calls() == batch and before == relations()

        for loss in (True, False):
            check_revocation(index, host, snap, quote, column, grant_loss=loss)
            assert all(json.loads(r) == {"gap": "stale"} for r in answers(snap).values())
            fresh = ready(host)
            assert fresh != snap and replace(batch.snapshot, generation=fresh.generation) == fresh
            restored = host.calls()
            assert restored == replace(
                batch,
                snapshot=fresh,
                outgoing=tuple(
                    (key, replace(fact, snapshot=fresh)) for key, fact in batch.outgoing
                ),
                incoming=tuple(
                    (key, replace(fact, snapshot=fresh)) for key, fact in batch.incoming
                ),
            )
            assert answers(fresh) == expected and host.calls() == restored and before == relations()
            assert all(json.loads(r) == {"gap": "stale"} for r in answers(snap).values())
            snap = fresh

    with index.read_session() as reads:
        for (p, name), owner in bytecode.items():
            result = json.loads(expected[p, name])
            target = reads.get_symbols_by_handles([result["h"]])[result["h"]]
            assert target.file_path == result["file"] == f"{owner}/Rates.java"
            assert target.name == "price" and target.start_line == result["line"] == 2
            assert set(result) == {"h", "file", "line", "source", "truncated"}
            assert result["truncated"] is False and len(expected[p, name].encode()) <= 1024
            assert result["source"] == JAVA[owner].splitlines()[1]
