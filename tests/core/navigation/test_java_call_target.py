"""Fixed Java call lookup requires a published generation and an owned indexed use."""

import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import Mock, patch
from zipfile import ZipFile, ZipInfo

import pytest

from synapse.core.index import ReadProjections, SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_java_call_target, inspect_kotlin_java_call_target
from synapse.core.semantics import Evidence, Location, Snapshot
from synapse.core.watch import SemanticWorkspace, gradle_workspace, javac_workspace
from synapse.core.workspace import db_file_path

APP = """class App {
    int run(byte b, Byte box) { /* 📦 */ return Fees.pick(b) + Fees.pick(box); }
    int other() { return 0; }
}
""".encode()
FEES = b"""class Fees {
    static int pick(Byte n) { return 2; }
    static int pick(int n) {
        // one
        // two
        // three
        // four
        return 1;
    }
}
"""
COLUMN = APP.splitlines()[1].index(b"pick") + 1


def project(
    root: Path, fees: bytes = FEES, *, src: str = "", app: bytes = APP
) -> tuple[SymbolIndex, str]:
    folder = root / src
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "App.java").write_bytes(app)
    (folder / "Fees.java").write_bytes(fees)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_file_path(root), read_only=True)
    with index.read_session() as reads:
        (caller,) = [
            symbol_handle(s.id)
            for s in reads.list_symbols_for_file((Path(src) / "App.java").as_posix())
            if s.name == "run"
        ]
    return index, caller


def published(
    root: Path, fees: bytes = FEES, *, app: bytes = APP
) -> tuple[Mock, Snapshot, Evidence]:
    snap = Snapshot.capture(
        root,
        {"App.java": app, "Fees.java": fees},
        provider="javac",
        version="25",
        build="test",
        generation="one",
    )
    start = app.index(b"pick")
    owner = app.index(b"run")
    dest = fees.index(b"pick(int")
    fact = Evidence(
        snap,
        Location("App.java", start, start + 4, ()),
        "call",
        "pick",
        (Location("Fees.java", dest, dest + 4, ()),),
        Location("App.java", owner, owner + 3, ()),
    )
    host = Mock(spec=SemanticWorkspace, root=root)
    host.current.return_value = snap
    host.at.return_value = (fact,)
    return host, snap, fact


def test_provider_pinning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    index, caller = project(root)
    host, snap, fact = published(root)
    foreign = replace(snap, provider="kotlinc")
    for lookup, request in (
        (inspect_java_call_target, foreign),
        (inspect_kotlin_java_call_target, snap),
    ):
        host.current.return_value = request
        assert json.loads(lookup(index, host, request, caller, 2, COLUMN)) == {"gap": "stale"}
    host.current.assert_not_called()
    host.current.return_value = foreign
    assert json.loads(inspect_kotlin_java_call_target(index, host, foreign, caller, 2, COLUMN)) == {
        "gap": "unsupported-site"
    }
    host.at.assert_not_called()
    host.current.return_value = snap
    host.at.return_value = (replace(fact, snapshot=foreign),)
    assert json.loads(inspect_java_call_target(index, host, snap, caller, 2, COLUMN)) == {
        "gap": "stale"
    }


def test_same_java_target_from_distinct_callers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    code = b"""fun quote(): Int { return Fees.pick(1) }
class Box {
    fun member(): Int { return Fees.pick(1) }
}
"""
    (root / "Cart.kt").write_bytes(code)
    index, caller = project(root)
    before = relations(index)
    host, snap, fact = published(root)
    expected = inspect_java_call_target(index, host, snap, caller, 2, COLUMN)
    assert json.loads(expected)["line"] == 3
    with index.read_session() as reads:
        handles = {s.name: symbol_handle(s.id) for s in reads.list_symbols_for_file("Cart.kt")}
    kotlin = Snapshot.capture(
        root,
        {"Cart.kt": code, "Fees.java": FEES},
        provider="kotlinc",
        version="test",
        build="test",
        generation="one",
    )
    host.current.return_value = kotlin
    host.at.reset_mock()
    start = code.index(b"pick")
    owner = code.index(b"quote")
    host.at.return_value = (
        replace(
            fact,
            snapshot=kotlin,
            site=Location("Cart.kt", start, start + 4, ()),
            owner=Location("Cart.kt", owner, owner + 5, ()),
        ),
    )
    args = (index, host, kotlin)
    assert inspect_kotlin_java_call_target(*args, handles["quote"], 1, start + 1) == expected
    column = code.splitlines()[2].index(b"pick") + 1
    rejected = inspect_kotlin_java_call_target(*args, handles["member"], 3, column)
    assert json.loads(rejected) == {"gap": "unsupported-site"}
    host.at.assert_called_once_with("Cart.kt", start)
    assert before and relations(index) == before


def test_point_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    index, caller = project(root)
    host, snap, fact = published(root)

    def read() -> str:
        return inspect_java_call_target(index, host, snap, caller, 2, COLUMN)

    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root.parent))
    assert json.loads(read()) == {"gap": "untrusted"}
    host.current.assert_not_called()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with index.read_session() as reads:
        (dest,) = [
            symbol_handle(s.id)
            for s in reads.list_symbols_for_file("Fees.java")
            if s.start_line == 3
        ]
    assert json.loads(read()) == dict(
        h=dest,
        file="Fees.java",
        line=3,
        source=b"\n".join(FEES.splitlines()[2:7]).decode(),
        truncated=True,
    )
    host.at.assert_called_once_with("App.java", fact.site.start)
    for line, col in ((0, COLUMN), (3, COLUMN), (2, 0), (2, -1), (2, 999), (2, 1)):
        assert set(json.loads(inspect_java_call_target(index, host, snap, caller, line, col))) == {
            "gap"
        }
    host.at.assert_called_once()
    for facts, reason in [
        ((), "no-evidence"),
        ((fact, fact), "ambiguous"),
        ((replace(fact, targets=fact.targets * 2),), "ambiguous"),
        ((replace(fact, role="declaration"),), "unsupported-site"),
        ((replace(fact, site=replace(fact.site, start=fact.site.start + 1)),), "unsupported-site"),
        ((replace(fact, snapshot=replace(snap, generation="old")),), "stale"),
    ]:
        host.at.return_value = facts
        assert json.loads(read()) == {"gap": reason}
    host.at.return_value = (fact,)
    with patch.object(ReadProjections, "reference_at", return_value=None):
        assert json.loads(read()) == {"gap": "unindexed-site"}
    for invalid in (replace(snap, root=root.parent), replace(snap, provider="other")):
        host.current.return_value = invalid
        assert json.loads(inspect_java_call_target(index, host, invalid, caller, 2, COLUMN)) == {
            "gap": "stale"
        }
    host.current.side_effect = [snap, None]
    assert json.loads(read()) == {"gap": "stale"}


def test_wrong_indexed_owner_and_changed_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    index, caller = project(root)
    host, snap, _ = published(root)

    def read() -> str:
        return inspect_java_call_target(index, host, snap, caller, 2, COLUMN)

    with index.read_session() as reads:
        (other,) = [
            symbol_handle(s.id)
            for s in reads.list_symbols_for_file("App.java")
            if s.name == "other"
        ]
        row = reads.reference_at("App.java", 2, COLUMN)
        assert row
    assert json.loads(inspect_java_call_target(index, host, snap, other, 2, COLUMN)) == {
        "gap": "outside-caller"
    }
    with patch.object(
        ReadProjections, "reference_at", return_value=replace(row, from_symbol_id="another")
    ):
        assert json.loads(read()) == {"gap": "owner-conflict"}
    for file, raw in (("App.java", APP), ("Fees.java", FEES)):
        (root / file).write_bytes(raw + b" ")
        assert json.loads(read()) == {"gap": "stale"}
        (root / file).write_bytes(raw)
    host, snap, _ = published(root, FEES + b" ")
    (root / "Fees.java").write_bytes(FEES + b" ")
    assert json.loads(read()) == {"gap": "stale"}


def test_limit_is_encoded_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    fees = FEES.replace(b"// one", b"// " + "📦".encode() * 260)
    index, caller = project(root, fees)
    host, snap, _ = published(root, fees)
    assert json.loads(inspect_java_call_target(index, host, snap, caller, 2, COLUMN)) == {
        "gap": "budget"
    }


def ready(host: SemanticWorkspace) -> Snapshot:
    deadline = monotonic() + 15
    while not (snap := host.current()):
        # A withdrawn Gradle export retains its error until the next successful poll.
        assert monotonic() < deadline, host.error
        sleep(0.01)
    return snap


@pytest.fixture
def jdk(tmp_path: Path) -> Path:
    if not os.getenv("SYNAPSE_TEST_JDK_BIN"):
        pytest.skip("requires an explicit JDK")
    work = tmp_path.resolve()
    jdk = Path(os.environ["SYNAPSE_TEST_JDK_BIN"]).resolve(strict=True)
    helper = Path(__file__).resolve().parents[3] / "backends/java/SynapseJavac.java"
    subprocess.run(
        [jdk / "javac", "-proc:none", "-d", work, helper],
        cwd=work,
        env={"HOME": str(work), "PATH": str(jdk)},
        check=True,
        timeout=30,
    )
    return jdk


def test_live_overloads_and_restored_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, jdk: Path
) -> None:
    work = tmp_path.resolve()
    root = work / "project"
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    index, caller = project(root)
    host = javac_workspace(
        root,
        java=jdk / "java",
        helper=work / "SynapseJavac.class",
        sources=("App.java", "Fees.java"),
    )

    def read(snap: Snapshot, col: int = COLUMN) -> str:
        return inspect_java_call_target(index, host, snap, caller, 2, col)

    with host.watch(events=False):
        snap = ready(host)
        batch = host.calls()
        assert batch and len(batch.outgoing) == 2
        with patch("synapse.core.semantics.java.run_helper") as run:
            first = read(snap)
            second = read(snap, APP.splitlines()[1].rindex(b"pick") + 1)
            assert json.loads(first)["line"] == 3
            assert json.loads(second)["line"] == 2
            assert json.loads(read(snap, COLUMN + 1)) == {"gap": "no-evidence"}
            assert host.calls() == batch
            run.assert_not_called()
        target = root / "Fees.java"
        target.write_bytes(FEES.replace(b"return 1", b"return 9"))
        assert json.loads(read(snap)) == {"gap": "stale"}
        changed = ready(host)
        assert changed != snap and json.loads(read(changed)) == {"gap": "stale"}
        target.write_bytes(FEES)
        restored = ready(host)
        assert restored not in (snap, changed)
        assert json.loads(read(snap)) == {"gap": "stale"}
        assert read(restored) == first
        monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
        assert json.loads(read(restored)) == {"gap": "untrusted"}


JAVA_BUILD = """plugins { id 'java' }
compileJava {
    options.release.set(JavaVersion.current().majorVersion.toInteger())
    options.incremental = false
    options.compilerArgs.add('-proc:none')
    options.encoding = 'UTF-8'
    modularity.inferModulePath = false
}
"""


def approved_export(root: Path, jdk: Path, *, external: bool = False) -> tuple[Path, str]:
    """The test host builds only this generated project, before creating the monitor."""
    work = root.parent
    (root / "settings.gradle").write_text("rootProject.name = 'lookup'")
    (root / "build.gradle").write_text(JAVA_BUILD)
    if external:
        with (root / "build.gradle").open("a") as script:
            script.write("dependencies { implementation files('../input.jar') }\n")
    export, digest = export_task(root, jdk, ":compileJava")
    if external:
        data = json.loads(export.read_bytes())["data"]
        jar = work / "input.jar"
        assert data["classpath"] == [str(jar)]
        assert data["hashes"][str(jar)] == sha256(jar.read_bytes()).hexdigest()
    return export, digest


def export_task(root: Path, jdk: Path, task: str) -> tuple[Path, str]:
    work = root.parent
    exporter = Path(__file__).resolve().parents[2] / "fixtures/gradle/export.gradle"
    log = subprocess.check_output(
        [
            Path(os.environ["SYNAPSE_TEST_GRADLE"]).resolve(strict=True),
            "--offline",
            "--no-daemon",
            "--no-build-cache",
            "--max-workers=1",
            "--gradle-user-home",
            work / "gradle-home",
            "--init-script",
            exporter,
            "-Porg.gradle.java.installations.auto-detect=false",
            "-Porg.gradle.java.installations.auto-download=false",
            task,
        ],
        cwd=root,
        env={"HOME": str(work), "JAVA_HOME": str(jdk.parent), "PATH": f"{jdk}:/usr/bin:/bin"},
        text=True,
        timeout=90,
    )
    (data,) = [json.loads(line[7:]) for line in log.splitlines() if line.startswith("JAVA06 ")]
    completed = [line[9:] for line in log.splitlines() if line.startswith("COMPILED ")]
    assert completed == [task] and data["options"]["release"] == data["language"]
    raw = json.dumps(
        dict(
            format="synapse-gradle/1",
            root=str(root),
            completed=completed,
            data=data,
            scripts={
                n: sha256((root / n).read_bytes()).hexdigest()
                for n in ("settings.gradle", "build.gradle")
            },
            inventory=sorted(
                p.relative_to(root).as_posix() for p in (root / "src").rglob("*.java")
            ),
        )
    ).encode()
    export = work / "active.json"
    export.write_bytes(raw)
    return export, sha256(raw).hexdigest()


def compiled_calls(root: Path, jdk: Path) -> list[str]:
    work = root.parent
    dump = subprocess.check_output(
        [jdk / "javap", "-c", "-classpath", root / "build/classes/java/main", "App"],
        cwd=work,
        env={"HOME": str(work), "PATH": str(jdk)},
        text=True,
        timeout=30,
    )
    return [line.split("Fees.pick:")[1] for line in dump.splitlines() if "Fees.pick:" in line]


def gradle_host(root: Path, jdk: Path, export: Path, digest: str) -> SemanticWorkspace:
    return gradle_workspace(
        root,
        java=jdk / "java",
        helper=root.parent / "SynapseJavac.class",
        task=":compileJava",
        export=export,
        digest=digest,
    )


def check_overloads(index: SymbolIndex, first: str, second: str) -> None:
    for reply, line, param in ((first, 3, "int"), (second, 2, "Byte")):
        item = json.loads(reply)
        assert item["file"] == "src/main/java/Fees.java" and item["line"] == line
        assert f"pick({param} n)" in item["source"]
        with index.read_session() as reads:
            target = reads.get_symbols_by_handles([item["h"]])[item["h"]]
            assert (target.file_path, target.start_line) == (item["file"], line)


def relations(index: SymbolIndex) -> list[tuple[object, ...]]:
    with index.read_session() as reads:
        return [
            tuple(row) for row in reads.connection.execute("SELECT * FROM relations ORDER BY id")
        ]


def replace_preserving_mtime(path: Path, payload: bytes) -> None:
    previous = path.stat()
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(payload)
    os.utime(tmp, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    tmp.replace(path)
    current = path.stat()
    assert (current.st_size, current.st_mtime_ns) == (previous.st_size, previous.st_mtime_ns)


@pytest.mark.skipif(
    not os.getenv("SYNAPSE_TEST_GRADLE"), reason="requires an explicit Gradle executable"
)
def test_approved_gradle_call_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, jdk: Path
) -> None:
    work = tmp_path.resolve()
    root = work / "project"
    src = "src/main/java"
    index, caller = project(root, src=src)
    export, digest = approved_export(root, jdk)
    calls = compiled_calls(root, jdk)
    assert calls == ["(I)I", "(Ljava/lang/Byte;)I"]
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    host = gradle_host(root, jdk, export, digest)

    def read(request: Snapshot, column: int = COLUMN) -> str:
        return inspect_java_call_target(index, host, request, caller, 2, column)

    before = relations(index)
    assert before
    with host.watch(events=False):
        snap = ready(host)
        batch = host.calls()
        assert batch and len(batch.outgoing) == len(batch.incoming) == 2
        first = read(snap)
        second_column = APP.splitlines()[1].rindex(b"pick") + 1
        second = read(snap, second_column)
        check_overloads(index, first, second)
        assert host.calls() == batch
        for path, old, new in [
            (root / src / "Fees.java", b"return 1", b"return 9"),
            (export, b"compileJava", b"compileFake"),
        ]:
            raw = path.read_bytes()
            assert old in raw
            replace_preserving_mtime(path, raw.replace(old, new))
            assert json.loads(read(snap)) == {"gap": "stale"}
            assert host.current() is None and host.calls() is None
            replace_preserving_mtime(path, raw)
            fresh = ready(host)
            assert fresh != snap and json.loads(read(snap)) == {"gap": "stale"}
            assert read(fresh) == first and read(fresh, second_column) == second
            snap = fresh
        monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
        assert json.loads(read(snap)) == {"gap": "untrusted"}
    assert relations(index) == before


def input_jar(work: Path, jdk: Path, field_type: str) -> bytes:
    source = work / "Input.java"
    source.write_text(f"public class Input {{ public static {field_type} VALUE; }}")
    subprocess.run(
        [jdk / "javac", "-proc:none", source],
        cwd=work,
        env={"HOME": str(work), "PATH": str(jdk)},
        check=True,
        timeout=30,
    )
    return class_jar(work / "Input.class")


def class_jar(path: Path) -> bytes:
    data = path.read_bytes()
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        archive.writestr(ZipInfo(path.name), data)
        # Keep the byte and Byte variants the same size without extra archive entries.
        archive.comment = b" " * (1024 - len(data))
    return buf.getvalue()


@pytest.mark.skipif(
    not os.getenv("SYNAPSE_TEST_GRADLE"), reason="requires an explicit Gradle executable"
)
def test_gradle_external_jar_selects_overload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, jdk: Path
) -> None:
    work = tmp_path.resolve()
    root = work / "project"
    app = APP.replace(b"pick(b)", b"pick(Input.VALUE)")
    jar = work / "input.jar"
    jar.write_bytes(input_jar(work, jdk, "byte"))
    boxed = input_jar(work, jdk, "Byte")
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    check_jar_change(root, jdk, app, jar, boxed, lambda: approved_export(root, jdk, external=True))


def check_jar_change(
    root: Path,
    jdk: Path,
    app: bytes,
    jar: Path,
    boxed: bytes,
    approve: Callable[[], tuple[Path, str]],
) -> None:
    second = app.splitlines()[1].rindex(b"pick") + 1
    index, caller = project(root, src="src/main/java", app=app)
    before = relations(index)
    assert before
    primitive = jar.read_bytes()
    export, digest = approve()
    assert compiled_calls(root, jdk) == ["(I)I", "(Ljava/lang/Byte;)I"]
    host = gradle_host(root, jdk, export, digest)

    def read(request: Snapshot, column: int = COLUMN) -> str:
        return inspect_java_call_target(index, host, request, caller, 2, column)

    with host.watch(events=False):
        snap = ready(host)
        batch = host.calls()
        first = read(snap)
        control = read(snap, second)
        check_overloads(index, first, control)
        assert batch and len(batch.outgoing) == len(batch.incoming) == 2
        assert host.calls() == batch
        replace_preserving_mtime(jar, boxed)
        assert json.loads(read(snap)) == {"gap": "stale"}
        assert host.current() is None and host.calls() is None
        with pytest.raises(ValueError, match="Gradle dependency changed"):
            gradle_host(root, jdk, export, digest)
        replace_preserving_mtime(jar, primitive)
        restored = ready(host)
        assert restored != snap and json.loads(read(snap)) == {"gap": "stale"}
        assert read(restored) == first and read(restored, second) == control

    # Only the test host may approve a different dependency and run a clean task.
    export.unlink()
    (root / "build").rename(root.parent / "previous-build")
    replace_preserving_mtime(jar, boxed)
    export, new_digest = approve()
    assert new_digest != digest and compiled_calls(root, jdk) == ["(Ljava/lang/Byte;)I"] * 2
    with pytest.raises(ValueError, match="Gradle input changed"):
        gradle_host(root, jdk, export, digest)
    host = gradle_host(root, jdk, export, new_digest)
    with host.watch(events=False):
        fresh = ready(host)
        assert fresh.hashes == snap.hashes and fresh.build != snap.build
        assert json.loads(read(restored)) == {"gap": "stale"}
        updated = host.calls()
        assert updated and len(updated.outgoing) == len(updated.incoming) == 2
        assert read(fresh) == read(fresh, second) == control
        assert host.calls() == updated
        with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=""):
            assert json.loads(read(fresh)) == {"gap": "untrusted"}
    assert relations(index) == before


def transitive_build(work: Path, jdk: Path, kind: str, app: bytes) -> Path:
    root = work / ("primitive" if kind == "byte" else "boxed")
    root.mkdir()
    (root / "settings.gradle").write_text("rootProject.name='suite'\ninclude 'leaf','bridge','app'")
    script = Path(__file__).resolve().parents[2] / "fixtures/gradle/transitive.gradle"
    (root / "build.gradle").write_bytes(script.read_bytes())
    for name, content in {
        "leaf/Leaf": f"public class Leaf {{ public static {kind} VALUE; }}".encode(),
        "bridge/Bridge": b"public class Bridge extends Leaf {}",
        "app/App": app,
        "app/Fees": FEES,
    }.items():
        module, cls = name.split("/")
        src = root / module / "src/main/java"
        src.mkdir(parents=True, exist_ok=True)
        (src / f"{cls}.java").write_bytes(content)
    task = ":app:compileJava"
    export, digest = export_task(root, jdk, task)
    data = json.loads(export.read_bytes())["data"]
    assert data["task"] == task
    assert [Path(entry).relative_to(root).parts[0] for entry in data["classpath"]] == [
        "bridge",
        "leaf",
    ]
    with (
        patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)),
        pytest.raises(ValueError, match="explicit task"),
    ):
        gradle_workspace(
            root,
            java=jdk / "java",
            helper=work / "SynapseJavac.class",
            task=task,
            export=export,
            digest=digest,
        )
    export.unlink()
    return root


def module_jar(build: Path, module: str) -> bytes:
    return class_jar(build / module / "build/classes/java/main" / f"{module.capitalize()}.class")


@pytest.mark.skipif(
    not os.getenv("SYNAPSE_TEST_GRADLE"), reason="requires an explicit Gradle executable"
)
def test_gradle_transitive_overload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, jdk: Path
) -> None:
    work = tmp_path.resolve()
    app = APP.replace(b"pick(b)", b"pick(Bridge.VALUE)")
    primitive = transitive_build(work, jdk, "byte", app)
    boxed = transitive_build(work, jdk, "Byte", app)
    assert module_jar(primitive, "bridge") == module_jar(boxed, "bridge")
    # Independent consumer with the same class bytes and a local, transitive POM.
    root = work / "consumer"
    root.mkdir()
    (root / "settings.gradle").write_text("rootProject.name='consumer'")
    (root / "build.gradle").write_text(
        JAVA_BUILD
        + """
repositories { maven { url = uri('../repo') } }
dependencies { implementation 'fixture:bridge:1' }
"""
    )
    for module in ("bridge", "leaf"):
        folder = work / "repo/fixture" / module / "1"
        folder.mkdir(parents=True)
        dep = (
            """<dependencies><dependency><groupId>fixture</groupId>
        <artifactId>leaf</artifactId><version>1</version></dependency></dependencies>"""
            if module == "bridge"
            else ""
        )
        (folder / f"{module}-1.pom").write_text(f"""<project><modelVersion>4.0.0</modelVersion>
        <groupId>fixture</groupId><artifactId>{module}</artifactId><version>1</version>{dep}</project>""")
        (folder / f"{module}-1.jar").write_bytes(module_jar(primitive, module))
    leaf = work / "repo/fixture/leaf/1/leaf-1.jar"
    original = leaf.read_bytes()
    replacement = module_jar(boxed, "leaf")
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))

    def approve() -> tuple[Path, str]:
        build = primitive if leaf.read_bytes() == original else boxed
        export, digest = export_task(root, jdk, ":compileJava")
        data = json.loads(export.read_bytes())["data"]
        assert [Path(p).name for p in data["classpath"]] == ["bridge-1.jar", "leaf-1.jar"]
        assert data["hashes"][str(leaf)] == sha256(leaf.read_bytes()).hexdigest()
        assert compiled_calls(build / "app", jdk) == compiled_calls(root, jdk)
        out = "build/classes/java/main/App.class"
        assert (build / "app" / out).read_bytes() == (root / out).read_bytes()
        return export, digest

    check_jar_change(root, jdk, app, leaf, replacement, approve)
