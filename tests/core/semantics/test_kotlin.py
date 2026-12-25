"""Kotlin compiler evidence and host trust boundaries without a JVM."""

import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.semantics import Evidence, KotlinCalls, Snapshot, UnsupportedInputs, bind
from synapse.core.semantics.kotlin import _decode
from synapse.core.watch import kotlin_workspace
from synapse.core.workspace import db_file_path

KT = "fun quote(s: String): Int = /* 📦 */ Rates.price(s)"
JAVA = "class Rates { static int price(String s) { return 1; } }"
ENTRY = "/tmp/0.jar!/Rates.class"
CLASS = "a" * 64
DECL = ["Rates", f"price\tkotlin.String\t{JAVA.index('price')}"]
POS = KT.index("price") + 1
ROW = f"quote\t0\t{len(KT) + 1}\t{POS}\t{len(KT) + 1}\tRates.price\tkotlin.String\t{ENTRY}\t{CLASS}"


@pytest.fixture
def query(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> KotlinCalls:
    base = tmp_path.resolve()
    root = base / "src"
    root.mkdir()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "Parcel.kt").write_bytes(KT.encode())
    (root / "Rates.java").write_text(JAVA)
    home = base / "kotlin"
    (home / "lib").mkdir(parents=True)
    (home / "build.txt").write_text("test")
    plugin = base / "plugin.jar"
    plugin.write_bytes(b"approved")
    jar = base / "rates.jar"
    with ZipFile(jar, "w") as archive:
        archive.writestr("Rates.class", b"class")
    return KotlinCalls(
        root,
        Path(sys.executable).resolve(),
        home,
        plugin,
        sha256(plugin.read_bytes()).hexdigest(),
        "Parcel.kt",
        "Rates.java",
        sha256(JAVA.encode()).hexdigest(),
        (jar,),
        jar,
        sha256(jar.read_bytes()).hexdigest(),
    )


def capture(query: KotlinCalls) -> tuple[Snapshot, dict[str, bytes]]:
    build, sources = query.inputs()
    return Snapshot.capture(
        query.root, sources, provider="kotlinc", version="test", build=build, generation="one"
    ), sources


@pytest.mark.parametrize("separator", ["  ", "\t ", "", " other "])
def test_owner_separator(query: KotlinCalls, separator: str) -> None:
    prefix = "// 📦\n"
    text = prefix + KT.replace("fun ", "fun" + separator)
    (query.root / query.caller).write_bytes(text.encode())
    snap, sources = capture(query)
    begin = len(prefix.encode("utf-16-le")) // 2
    end = len(text.encode("utf-16-le")) // 2
    pos = text.index("price") + 2
    row = f"quote\t{begin}\t{end}\t{pos}\t{end}\tRates.price\tkotlin.String\t{ENTRY}\t{CLASS}"

    def decode() -> None:
        batch = _decode(
            snap,
            sources,
            {query.caller: query.caller},
            {query.source: (DECL, ENTRY, CLASS)},
            f"synapse-kotlin/1\n{row}\ndone\n".encode(),
        )
        (fact,) = batch[query.caller, text.encode().index(b"price")]
        assert fact.owner and fact.owner.start == text.encode().index(b"quote")

    if separator.isspace():
        decode()
    else:
        with pytest.raises(ValueError):
            decode()


def test_owner_and_origin(query: KotlinCalls) -> None:
    snap, sources = capture(query)

    def decode(row: str, declarations: list[str]) -> None:
        raw = f"synapse-kotlin/1\n{row}\ndone\n".encode()
        batch = _decode(
            snap,
            sources,
            {query.caller: query.caller},
            {query.source: (declarations, ENTRY, CLASS)},
            raw,
        )
        (fact,) = batch[query.caller, KT.encode().index(b"price")]
        with SymbolIndex(db_file_path(query.root), read_only=True).read_session() as reads:
            (caller,) = reads.list_symbols_for_file(query.caller)
            bound = bind(reads, fact, snap)
            assert bound.owner_handle == symbol_handle(caller.id) and bound.call_site
            assert bound.call_site.start_byte_col == KT.encode().index(b"price") + 1

    assert not index_workspace(query.root).failed_files
    decode(ROW, DECL)
    for wrong in (
        "",
        ROW.replace(ENTRY, "/tmp/1.jar!/Rates.class"),
        ROW.replace(CLASS, "b" * 64),
        ROW.replace("quote", "other"),
        ROW.replace("kotlin.String", "kotlin.Int"),
        ROW.replace("Rates.price", "Other.price"),
        ROW + "\n" + ROW,
    ):
        with pytest.raises(ValueError):
            decode(wrong, DECL)
    with pytest.raises(UnsupportedInputs):
        decode(ROW, DECL + DECL[1:])
    with pytest.raises(ValueError):
        decode(ROW, ["Rates", "price\tkotlin.String\t0"])


def test_no_compiler_on_stale_or_unapproved_inputs(
    query: KotlinCalls, monkeypatch: pytest.MonkeyPatch
) -> None:
    snap, sources = capture(query)
    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        for bad in (
            replace(query, caller="../Parcel.kt"),
            replace(query, source=str(query.root / query.source)),
            replace(query, classpath=()),
            replace(query, classpath=(query.origin, query.origin)),
            replace(query, plugin=query.root / query.caller),
            replace(query, home=query.root),
        ):
            with pytest.raises(ValueError):
                bad.inputs()
        for bad in (
            replace(query, source_sha256=""),
            replace(query, archive_sha256=""),
            replace(query, plugin_sha256=""),
        ):
            with pytest.raises(UnsupportedInputs):
                bad.export(snap, sources, Event())
        (query.root / query.caller).write_bytes((KT + " ").encode())
        with pytest.raises(ValueError, match="changed"):
            query.export(snap, sources, Event())
        for grant in ("", str(query.root.parent)):
            monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", grant)
            with pytest.raises(ValueError, match="grant"):
                query.export(snap, sources, Event())
        run.assert_not_called()


def test_order_and_closed_classpath(query: KotlinCalls) -> None:
    other = query.root.parent / "other.jar"
    with ZipFile(other, "w") as jar:
        jar.writestr("META-INF/MANIFEST.MF", "Class-Path: more.jar\n")
    both = replace(query, classpath=(query.origin, other))
    snap, sources = capture(both)
    assert snap.build != replace(query, classpath=(other, query.origin)).inputs()[0]
    with pytest.raises(UnsupportedInputs, match="class-only"):
        both.export(snap, sources, Event())


def test_grant_withdrawal(query: KotlinCalls, monkeypatch: pytest.MonkeyPatch) -> None:
    host = kotlin_workspace(
        query.root,
        java=query.java,
        kotlin_home=query.home,
        plugin=query.plugin,
        plugin_sha256=query.plugin_sha256,
        caller=query.caller,
        source=query.source,
        source_sha256=query.source_sha256,
        classpath=query.classpath,
        origin=query.origin,
        archive_sha256=query.archive_sha256,
    )

    def helper(
        name: str,
        command: list[Path],
        request: bytes,
        cancel: Event,
        *args: str,
        env: dict[str, str],
    ) -> bytes:
        if args[2] == "KotlinDeclarations":
            (Path(args[-1]) / "Rates.class").write_bytes(b"class")
            return "\n".join(DECL).encode()
        archive_path = Path(args[-1]).parents[1] / "0.jar"
        record = ROW.replace(ENTRY, f"{archive_path}!/Rates.class").replace(
            CLASS, sha256(b"class").hexdigest()
        )
        return f"synapse-kotlin/1\n{record}\ndone\n".encode()

    with (
        patch("synapse.core.semantics.kotlin.run_helper", side_effect=helper),
        host.watch(events=False),
    ):
        deadline = monotonic() + 5
        while (batch := host.calls()) is None:
            assert not host.error and monotonic() < deadline, host.error
            sleep(0.01)
        assert len(batch.outgoing) == 1
        monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
        assert host.calls() is None and host.current() is None


def test_multifile_ir_is_keyed_by_full_path_and_qualified_class(query: KotlinCalls) -> None:
    callers = {f"/private/{p}/Parcel.kt": f"{p}/Parcel.kt" for p in ("east", "west")}
    sources = {}
    classes = {}
    sections = []
    for path, file in callers.items():
        package = file.split("/")[0]
        other = "west" if package == "east" else "east"
        sources[file] = KT.encode()
        source = f"{other}/Rates.java"
        sources[source] = JAVA.encode()
        entry = f"/tmp/0.jar!/{other}/Rates.class"
        classes[source] = ([other + ".Rates", DECL[1]], entry, CLASS)
        row = ROW.replace("Rates.price", other + ".Rates.price").replace(ENTRY, entry)
        sections.append(f"file\t{path}\n{row}")
    snap = Snapshot.capture(
        query.root, sources, provider="kotlinc", version="test", build="test", generation="one"
    )

    def decode(text: str) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        return _decode(
            snap, sources, callers, classes, f"synapse-kotlin/2\n{text}\ndone\n".encode()
        )

    body = "\n".join(reversed(sections))
    batch = decode(body)
    assert len(batch) == 2
    for caller, target in (("east", "west"), ("west", "east")):
        (fact,) = batch[f"{caller}/Parcel.kt", KT.encode().index(b"price")]
        assert fact.owner and fact.owner.file == fact.site.file == f"{caller}/Parcel.kt"
        assert fact.targets[0].file == f"{target}/Rates.java"
    for broken in (
        sections[0],
        body + "\n" + sections[0],
        body.replace("/private/east/Parcel.kt", "Parcel.kt"),
        body.replace("west/Rates.class", "east/Rates.class"),
        body.replace("west.Rates.price", "east.Rates.price"),
        body.split("\n", 1)[1],
    ):
        with pytest.raises(UnsupportedInputs):
            decode(broken)
    with pytest.raises(UnsupportedInputs):
        _decode(snap, sources, callers, classes, f"synapse-kotlin/1\n{ROW}\ndone\n".encode())
    classes["east/Rates.java"] = classes["west/Rates.java"]
    with pytest.raises(UnsupportedInputs, match="Duplicate Java class"):
        decode(body)


def test_extra_file_approval_and_limits(query: KotlinCalls) -> None:
    for bad in (
        replace(query, extra_callers=(query.caller,)),
        replace(query, extra_sources=((query.source, query.source_sha256),)),
        replace(query, extra_callers=("../Escape.kt",)),
        replace(query, extra_callers=tuple(f"{i}.kt" for i in range(8))),
        replace(query, extra_sources=tuple((f"{i}.java", "") for i in range(8))),
    ):
        with pytest.raises(ValueError):
            bad.inputs()
    other = query.root / "Other.java"
    other.write_text("class Other {}")
    query = replace(query, extra_sources=((other.name, sha256(other.read_bytes()).hexdigest()),))
    snap, data = capture(query)
    other.write_text("class Other { }")
    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        with pytest.raises(UnsupportedInputs):
            query.export(snap, data, Event())
        other.unlink()
        with pytest.raises(FileNotFoundError):
            query.inputs()
        run.assert_not_called()
