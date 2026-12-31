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
from synapse.core.semantics import (
    Evidence,
    KotlinCalls,
    KotlinJavaBuild,
    Snapshot,
    UnsupportedInputs,
    bind,
)
from synapse.core.semantics.kotlin import _declarations, _decode
from synapse.core.watch import kotlin_workspace
from synapse.core.workspace import db_file_path

KT = "fun quote(s: String): Int = /* 📦 */ Rates.price(s)"
JAVA = "class Rates { static int price(String s) { return 1; } }"
ENTRY = "/tmp/0.jar!/Rates.class"
CLASS = "a" * 64
DECL = ["Rates", f"price\tkotlin.String\t{JAVA.index('price')}"]
POS = KT.index("price") + 1
ROW = f"quote\t0\t{len(KT) + 1}\t{POS}\t{len(KT) + 1}\tRates.price\tkotlin.String\t{ENTRY}\t{CLASS}"


def write_plugin(path: Path, protocol: bytes | None) -> None:
    with ZipFile(path, "w") as archive:
        archive.writestr("KotlinDeclarations.class", b"helper")
        if protocol is not None:
            archive.writestr("META-INF/synapse-kotlin-declarations", protocol)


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
    write_plugin(plugin, b"2\n")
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
    assert query.origin is not None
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
    assert query.origin is not None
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
        entry = f"/tmp/{other}.jar!/{other}/Rates.class"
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
        body.replace("west.jar", "east.jar"),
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


def test_joint_declarations_require_one_full_path_per_source() -> None:
    staged = {f"/private/{p}/Rates.java": f"{p}/Rates.java" for p in ("east", "west")}
    east, west = [f"class\t/private/{p}/Rates.java\t{p}.Rates\n{DECL[1]}" for p in ("east", "west")]
    text = f"{west}\n{east}"
    assert _declarations(staged, text.encode()) == {
        "east/Rates.java": ["east.Rates", DECL[1]],
        "west/Rates.java": ["west.Rates", DECL[1]],
    }
    for broken in (
        west,
        f"{west}\n{west}",
        text.replace("/private/east/Rates.java", "Rates.java"),
        text.replace("east.Rates", "../Rates"),
        text.replace("east.Rates", ".Rates"),
        "\n".join(DECL),
        f"{DECL[1]}\n{text}",
    ):
        with pytest.raises(UnsupportedInputs):
            _declarations(staged, broken.encode())


@pytest.mark.parametrize("joint", [False, True])
def test_second_binary_checked_before_kotlin(query: KotlinCalls, joint: bool) -> None:
    if not joint:
        write_plugin(query.plugin, None)
        query = replace(query, plugin_sha256=sha256(query.plugin.read_bytes()).hexdigest())
    other = query.root / "Other.java"
    other.write_text("class Other {}")
    assert query.origin is not None
    with ZipFile(query.origin, "a") as jar:
        jar.writestr("Other.class", b"wrong")
    query = replace(
        query,
        extra_sources=((other.name, sha256(other.read_bytes()).hexdigest()),),
        archive_sha256=sha256(query.origin.read_bytes()).hexdigest(),
    )
    snap, data = capture(query)

    def javac(*args: object, **kwargs: object) -> bytes:
        if not joint:
            assert len(args) == 9 and args[6] == "KotlinDeclarations"
            source, output = Path(str(args[-2])), Path(str(args[-1]))
            if source.name == "Rates.java":
                (output / "Rates.class").write_bytes(b"class")
                return "\n".join(DECL).encode()
            assert source.name == "Other.java" and not (output / "Rates.class").exists()
            (output / "Other.class").write_bytes(b"other")
            return b"Other"
        first, second, out = map(str, args[-3:])
        assert Path(first).name == "Rates.java" and Path(second).name == "Other.java"
        (Path(out) / "Rates.class").write_bytes(b"class")
        (Path(out) / "Other.class").write_bytes(b"other")
        return f"class\t{first}\tRates\n{DECL[1]}\nclass\t{second}\tOther".encode()

    with patch("synapse.core.semantics.kotlin.run_helper", side_effect=javac) as run:
        with pytest.raises(UnsupportedInputs, match="Java class differs"):
            query.export(snap, data, Event())
        assert run.call_count == (1 if joint else 2)


def test_protocol_change_requires_a_fresh_approval_and_snapshot(query: KotlinCalls) -> None:
    previous = capture(query)
    write_plugin(query.plugin, None)
    legacy = replace(query, plugin_sha256=sha256(query.plugin.read_bytes()).hexdigest())
    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        with pytest.raises(UnsupportedInputs, match="Unapproved plugin"):
            query.export(*previous, Event())
        with pytest.raises(ValueError, match="changed"):
            legacy.export(*previous, Event())
        run.assert_not_called()


@pytest.mark.parametrize("protocol", [b"", b"3\n", b"2\nextra"])
def test_unknown_protocol_never_runs(query: KotlinCalls, protocol: bytes) -> None:
    write_plugin(query.plugin, protocol)
    query = replace(query, plugin_sha256=sha256(query.plugin.read_bytes()).hexdigest())
    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        with pytest.raises(UnsupportedInputs, match="protocol"):
            query.export(*capture(query), Event())
        run.assert_not_called()


def test_invalid_helper_never_runs(query: KotlinCalls) -> None:
    def rejected(reason: str) -> None:
        approved = replace(query, plugin_sha256=sha256(query.plugin.read_bytes()).hexdigest())
        with pytest.raises(UnsupportedInputs, match=reason):
            approved.export(*capture(approved), Event())

    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        with ZipFile(query.plugin, "a") as jar, pytest.warns(UserWarning, match="Duplicate"):
            jar.writestr("META-INF/synapse-kotlin-declarations", b"2\n")
        rejected("protocol")
        with ZipFile(query.plugin, "w") as jar:
            jar.writestr("other.class", b"other")
        rejected("Expected one")
        query.plugin.write_bytes(b"invalid")
        rejected("Invalid Kotlin helper")
        run.assert_not_called()


def test_joint_failure_never_retries_as_legacy(two_archives: KotlinCalls) -> None:
    with patch(
        "synapse.core.semantics.kotlin.run_helper", side_effect=RuntimeError("javac")
    ) as run:
        with pytest.raises(RuntimeError, match="javac"):
            two_archives.export(*capture(two_archives), Event())
        run.assert_called_once()


def test_legacy_rejects_extended_inputs_before_launch(two_archives: KotlinCalls) -> None:
    write_plugin(two_archives.plugin, None)
    legacy = replace(
        two_archives, plugin_sha256=sha256(two_archives.plugin.read_bytes()).hexdigest()
    )
    left, origin, other, right = legacy.classpath
    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        for query in (
            replace(legacy, classpath=(left, origin, right), secondary_origin=None),
            replace(legacy, classpath=(origin, other), java_dependencies=()),
        ):
            with pytest.raises(UnsupportedInputs, match="Rebuild and approve"):
                query.export(*capture(query), Event())
        run.assert_not_called()


def test_java_dependencies_require_the_complete_ordered_classpath(query: KotlinCalls) -> None:
    a, b = (query.root.parent / f"{name}.jar" for name in ("a", "b"))
    for jar in (a, b):
        with ZipFile(jar, "w") as archive:
            archive.writestr("lib/Leaf.class", jar.name.encode())
    pins = tuple((path, sha256(path.read_bytes()).hexdigest()) for path in (a, b))
    assert query.origin is not None
    legacy = replace(query, classpath=(a, query.origin, b))
    approved = replace(legacy, java_dependencies=pins)
    assert legacy.inputs()[0] != approved.inputs()[0]
    swapped = replace(approved, classpath=(b, query.origin, a), java_dependencies=pins[::-1])
    assert swapped.inputs()[0] != approved.inputs()[0]
    for bad in (pins[:1], pins[::-1], pins + pins, ((query.origin, query.archive_sha256),)):
        with pytest.raises(ValueError, match="classpath order"):
            replace(legacy, java_dependencies=bad).inputs()

    def helper(*args: object, **kwargs: object) -> None:
        assert args[6] == "KotlinDeclarations"
        assert args[9] == "--"
        paths = [Path(str(p)) for p in args[7:9]]
        assert [p.read_bytes() for p in paths] == [a.read_bytes(), b.read_bytes()]
        assert all(p.parent == Path(str(args[-1])).parent for p in paths)

    snap, data = capture(approved)
    with patch("synapse.core.semantics.kotlin.run_helper", side_effect=helper) as run:
        assert approved.export(snap, data, Event()) == {}
        run.assert_called_once()
    b.write_bytes(a.read_bytes())
    assert approved.inputs()[0] != snap.build
    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        with pytest.raises(UnsupportedInputs, match="Unapproved Java dependency"):
            approved.export(*capture(approved), Event())
        run.assert_not_called()


@pytest.mark.parametrize("entry", ["Rates.class", "META-INF/MANIFEST.MF", "lib/Leaf.java"])
def test_approved_dependency_cannot_shadow_origin_or_extend_inputs(
    query: KotlinCalls, entry: str
) -> None:
    assert query.origin is not None
    path = query.root.parent / "other.jar"
    with ZipFile(path, "w") as archive:
        archive.writestr(entry, b"class")
    approved = replace(
        query,
        classpath=(path, query.origin),
        java_dependencies=((path, sha256(path.read_bytes()).hexdigest()),),
    )
    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        with pytest.raises(UnsupportedInputs, match="overlaps|class-only"):
            approved.export(*capture(approved), Event())
        run.assert_not_called()


def test_secondary_origin_owns_only_declared_extra_sources(query: KotlinCalls) -> None:
    other = query.root.parent / "other.jar"
    with ZipFile(other, "w") as archive:
        archive.writestr("Other.class", b"other")
    pin = sha256(other.read_bytes()).hexdigest()
    extra = ("Other.java", "More.java")
    for name in extra:
        (query.root / name).write_text(JAVA)
    assert query.origin is not None
    query = replace(
        query,
        classpath=(other, query.origin),
        extra_sources=tuple((name, query.source_sha256) for name in extra),
        secondary_origin=(other, pin, extra),
    )
    assert query.origin is not None
    build, _ = query.inputs()
    assert replace(query, secondary_origin=(other, pin, extra[:1])).inputs()[0] != build
    for path, names in (
        (query.origin, extra),
        (other.with_suffix(".missing"), extra),
        (other, ()),
        (other, (query.source,)),
        (other, ("Unknown.java",)),
        (other, extra + extra),
    ):
        with pytest.raises(ValueError, match="second archive"):
            replace(query, secondary_origin=(path, pin, names)).inputs()
    with pytest.raises(ValueError, match="classpath order"):
        replace(query, java_dependencies=((other, pin),)).inputs()
    with pytest.raises(ValueError, match="classpath order"):
        replace(query, classpath=(*query.classpath, other.with_suffix(".extra"))).inputs()

    other.write_bytes(query.origin.read_bytes())
    with patch("synapse.core.semantics.kotlin.run_helper") as run:
        with pytest.raises(UnsupportedInputs, match="Unapproved Java archive"):
            query.export(*capture(query), Event())
        duplicate = replace(query, secondary_origin=(other, query.archive_sha256, extra))
        with pytest.raises(UnsupportedInputs, match="Duplicate class across"):
            duplicate.export(*capture(duplicate), Event())
        run.assert_not_called()


@pytest.fixture
def two_archives(query: KotlinCalls) -> KotlinCalls:
    other = query.root / "Other.java"
    other.write_text("class Other {}")
    left, right, secondary = (query.root.parent / f"{n}.jar" for n in ("A", "B", "Other"))
    assert query.origin is not None
    for jar in (left, right, secondary):
        with ZipFile(jar, "w") as archive:
            archive.writestr(f"{jar.stem}.class", jar.stem.encode())
    return replace(
        query,
        classpath=(left, query.origin, secondary, right),
        java_dependencies=tuple((p, sha256(p.read_bytes()).hexdigest()) for p in (left, right)),
        extra_sources=((other.name, sha256(other.read_bytes()).hexdigest()),),
        secondary_origin=(secondary, sha256(secondary.read_bytes()).hexdigest(), (other.name,)),
    )


def test_one_way_build_isolates_sources_and_preserves_dependency_order(
    query: KotlinCalls, two_archives: KotlinCalls
) -> None:
    with pytest.raises(ValueError, match="two target archives"):
        replace(query, secondary_depends_on_primary=True).inputs()
    joint = two_archives
    left, _, _, right = joint.classpath
    other = query.root / "Other.java"
    split = replace(joint, secondary_depends_on_primary=True)
    snap, data = capture(split)
    assert snap.build != joint.inputs()[0]
    outputs: list[Path] = []

    def javac(*args: object, **kwargs: object) -> bytes | None:
        assert args[6] == "KotlinDeclarations" and args[-3] == "--"
        source, out = map(Path, map(str, args[-2:]))
        jars = [Path(str(p)).read_bytes() for p in args[7:-3]]
        if not outputs:
            assert source.name == query.source
            assert jars == [left.read_bytes(), right.read_bytes()]
            outputs.append(out)
            (out / "Rates.class").write_bytes(b"class")
            return "\n".join(DECL).encode()
        assert source.name == other.name and out != outputs[0]
        assert query.origin is not None
        assert jars == [left.read_bytes(), query.origin.read_bytes(), right.read_bytes()]
        return None

    with patch("synapse.core.semantics.kotlin.run_helper", side_effect=javac) as run:
        assert split.export(snap, data, Event()) == {}
        assert run.call_count == 2

    def wrong_primary(*args: object, **kwargs: object) -> bytes:
        (Path(str(args[-1])) / "Rates.class").write_bytes(b"substitute")
        return "\n".join(DECL).encode()

    with patch("synapse.core.semantics.kotlin.run_helper", side_effect=wrong_primary) as run:
        with pytest.raises(UnsupportedInputs, match="Java class differs"):
            split.export(snap, data, Event())
        run.assert_called_once()


def test_task_settings_are_pinned_to_the_build(two_archives: KotlinCalls) -> None:
    left, origin, _, right = two_archives.classpath
    a = KotlinJavaBuild((right, left), 17)
    b = KotlinJavaBuild((origin, right), 21, True)
    split = replace(two_archives, secondary_depends_on_primary=True)
    query = replace(split, java_builds=(a, b))
    snap, data = capture(query)
    assert snap.build != split.inputs()[0]
    for tasks in (
        (replace(a, release=21), b),
        (a, replace(b, parameters=False)),
        (replace(a, classpath=(left, right)), b),
        (a, replace(b, classpath=(origin,))),
    ):
        changed = replace(query, java_builds=tasks)
        assert changed.inputs()[0] != snap.build
        with pytest.raises(ValueError, match="inputs changed"):
            changed.export(snap, data, Event())

    def javac(*args: object, **kwargs: object) -> bytes | None:
        sep = args.index("--")
        jars = [Path(str(p)).read_bytes() for p in args[7:sep]]
        if Path(str(args[-2])).name == query.source:
            assert jars == [right.read_bytes(), left.read_bytes()]
            assert args[sep + 1 : -2] == ("--release", "17")
            (Path(str(args[-1])) / "Rates.class").write_bytes(b"class")
            return "\n".join(DECL).encode()
        assert jars == [origin.read_bytes(), right.read_bytes()]
        assert args[sep + 1 : -2] == ("--release", "21", "-parameters")
        return None

    with patch("synapse.core.semantics.kotlin.run_helper", side_effect=javac) as run:
        assert query.export(snap, data, Event()) == {}
        assert run.call_count == 2


def test_task_settings_cannot_expand_approvals(two_archives: KotlinCalls) -> None:
    left, origin, secondary, right = two_archives.classpath
    a = KotlinJavaBuild((), 17)
    b = KotlinJavaBuild((origin,), 21)
    with pytest.raises(ValueError, match="one-way"):
        replace(two_archives, java_builds=(a, b)).inputs()
    for tasks in (
        (replace(a, release=True), b),
        (replace(a, release=0), b),
        (replace(a, classpath=(left, left)), b),
        (replace(a, classpath=(origin,)), b),
        (replace(a, classpath=(secondary,)), b),
        (a, replace(b, classpath=(origin, secondary))),
        (a, replace(b, classpath=(right,))),
        (a, replace(b, classpath=(origin, left.with_name("unapproved.jar")))),
    ):
        with pytest.raises(ValueError, match="task settings"):
            replace(two_archives, secondary_depends_on_primary=True, java_builds=tasks).inputs()


def test_kotlin_source_set_binds_only_approved_files(query: KotlinCalls) -> None:
    local = KotlinCalls(
        query.root, query.java, query.home, query.plugin, query.plugin_sha256, query.caller
    )
    code = "fun quote() = fee()\nfun fee() = 1\n"
    (local.root / local.caller).write_bytes(code.encode())
    snapshot, sources = capture(local)
    row = "quote\t0\t19\t14\t19\tfee\t/approved.kt\t20"

    def decode(text: str) -> None:
        batch = _decode(
            snapshot,
            sources,
            {"/approved.kt": local.caller},
            {},
            f"synapse-kotlin/sources/1\n{text}\ndone\n".encode(),
        )
        (fact,) = batch[local.caller, 14]
        assert fact.targets[0].file == local.caller and fact.targets[0].start == 24

    decode(row)
    for invalid in (
        row.replace("/approved.kt", "/foreign.kt"),
        row.replace("20", "21"),
        row + "\n" + row,
    ):
        with pytest.raises(ValueError):
            decode(invalid)
    for invalid_set in (
        replace(local, extra_callers=(local.caller,)),
        replace(local, extra_callers=("other.kt",) * 8),
        replace(local, classpath=query.classpath),
    ):
        with pytest.raises(ValueError):
            invalid_set.inputs()


def test_kotlin_only_budget_counts_bytes_instead_of_files(query: KotlinCalls) -> None:
    extras = tuple(f"Extra{n}.kt" for n in range(99))
    local = KotlinCalls(
        query.root,
        query.java,
        query.home,
        query.plugin,
        query.plugin_sha256,
        query.caller,
        extra_callers=extras,
    )
    for name in extras:
        (query.root / name).write_text("package demo")
    assert len(local.inputs()[1]) == 100
    with (query.root / extras[0]).open("wb") as stream:
        stream.truncate(8 * 1024 * 1024)
    with pytest.raises(ValueError, match="8 MiB"):
        local.inputs()


def test_jvm_static_calls_follow_compiler_classpath(tmp_path: Path) -> None:
    from synapse.core.semantics.jvm_build import JvmBuild, JvmUnit
    from synapse.core.semantics.jvm_calls import static_calls

    data = {
        "other/Fees.kt": b"fun rate(x: Int) = x",
        "lib/Fees.kt": b"fun rate(x: Int) = x+1\nfun Int.tax() = this / 5",
        "lib/Price.java": b"class Price { static int calc(int x) { return x; } }",
        "App.kt": b"fun quote() = rate(Price.calc(1))\nfun twice() = rate(1)+rate(2)",
        "Caller.java": (
            b"class Caller { static int run() { return FeesKt.rate(1) + FeesKt.tax(1); } }"
        ),
    }
    snap = Snapshot.capture(
        tmp_path, data, provider="jvm-bytecode", version="test", build="test", generation="one"
    )
    units = (
        JvmUnit("-jvm-target", "17", (), ("other/Fees.kt",)),
        JvmUnit("-jvm-target", "17", (), ("lib/Fees.kt", "lib/Price.java")),
        JvmUnit("-jvm-target", "17", ("m1",), ("App.kt", "Caller.java")),
    )
    model = JvmBuild("Gradle", "test", "test", units, (), ())
    raw = b"""0 FeesKt
0 FeesKt Fees.kt rate (I)I 1
1 FeesKt
1 FeesKt Fees.kt rate (I)I 1
1 FeesKt Fees.kt tax (I)I 2
1 Price
1 Price Price.java calc (I)I 1
2 AppKt
2 AppKt App.kt quote ()I 1
2 AppKt App.kt quote ()I 1 FeesKt rate (I)I
2 AppKt App.kt quote ()I 1 Price calc (I)I
2 AppKt App.kt twice ()I 2
2 AppKt App.kt twice ()I 2 FeesKt rate (I)I
2 Caller
2 Caller Caller.java run ()I 1
2 Caller Caller.java run ()I 1 FeesKt rate (I)I
2 Caller Caller.java run ()I 1 FeesKt tax (I)I
done
""".replace(b" ", b"\t")
    batch = static_calls(snap, data, model, [], raw)
    assert len(batch) == 4
    for file, name, target in [
        ("App.kt", b"rate", "lib/Fees.kt"),
        ("App.kt", b"calc", "lib/Price.java"),
        ("Caller.java", b"rate", "lib/Fees.kt"),
        ("Caller.java", b"tax", "lib/Fees.kt"),
    ]:
        assert batch[file, data[file].index(name)][0].targets[0].file == target
    for cp in [(), ("m0", "m1")]:
        changed = replace(model, units=(*units[:2], replace(units[2], classpath=cp)))
        assert all(
            facts[0].targets[0].file != "lib/Fees.kt"
            for facts in static_calls(snap, data, changed, [], raw).values()
        )


def test_generic_ir_offsets_start_at_fun_after_modifiers(tmp_path: Path) -> None:
    text = "private fun <T> merge(x: T) = x\nfun <T> sort(x: T) = merge(x)"
    sources = {"Sort.kt": text.encode()}
    snap = Snapshot.capture(
        tmp_path, sources, provider="kotlinc", version="test", build="test", generation="one"
    )
    end = len(text)
    row = (
        f"sort\t{text.rindex('fun')}\t{end}\t{text.rindex('merge')}\t{end}"
        f"\tmerge\tSort.kt\t{text.index('fun')}"
    )
    batch = _decode(
        snap,
        sources,
        {"Sort.kt": "Sort.kt"},
        {},
        f"synapse-kotlin/sources/1\n{row}\ndone\n".encode(),
    )
    assert batch["Sort.kt", text.rindex("merge")][0].targets[0].start == text.index("merge")
