"""Java trust, snapshot and wire checks without a JDK."""

import sys
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

from synapse.core.semantics import JavacCalls, Snapshot
from synapse.core.semantics.java import _decode
from synapse.core.watch import javac_workspace

SOURCE = "class A { int run() { /* 📦 */ return leaf(); } }"
TARGET = "class B { int leaf() { return 7; } }"
FILES = {"a/A.java": SOURCE.encode(), "b/A.java": TARGET.encode()}
HEADER = "synapse-javac/1\t25\n"
ROW = (
    f"call\t0\t{SOURCE.index('run')}\trun\t{SOURCE.index('leaf') + 1}"
    f"\t1\t{TARGET.index('leaf')}\tleaf"
)


def snapshot(root: Path, build: str = "fixture") -> Snapshot:
    return Snapshot.capture(
        root, FILES, provider="javac", version="25", build=build, generation="one"
    )


def test_utf16_sites_and_duplicate_basenames(tmp_path: Path) -> None:
    snap = snapshot(tmp_path)
    rows = _decode(snap, FILES, (HEADER + ROW + "\ndone\n").encode())
    (fact,) = rows["a/A.java", SOURCE.encode().index(b"leaf")]
    assert fact.role == "call" and fact.owner and fact.owner.start == SOURCE.index("run")
    assert fact.site.original == (SOURCE.index("leaf") + 1, SOURCE.index("leaf") + 5)
    assert fact.targets[0].file == "b/A.java" and fact.targets[0].start == TARGET.index("leaf")


@pytest.mark.parametrize(
    "record",
    [
        ROW.replace("call", "maybe"),
        ROW.replace("leaf", "fake"),
        ROW.replace("run", "bad"),
        ROW.replace("call\t0", "call\t2"),
        ROW.replace("call\t0", "call\t-1"),
        ROW.replace("\trun\t", "\trun\t999"),
        ROW + "\n" + ROW,
        "error\tcompiler.err.ref.ambiguous",
    ],
)
def test_bad_row_rejects_batch(tmp_path: Path, record: str) -> None:
    with pytest.raises(ValueError):
        _decode(snapshot(tmp_path), FILES, (HEADER + record + "\ndone\n").encode())


def test_untrusted_or_changed_inputs_never_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve() / "module"
    root.mkdir()
    for path, data in FILES.items():
        (root / path).parent.mkdir()
        (root / path).write_bytes(data)
    jar = root.parent / "dep.jar"
    jar.write_bytes(b"old")
    helper = root.parent / "SynapseJavac.class"
    helper.write_bytes(b"helper")
    java = Path(sys.executable).resolve()
    query = JavacCalls(root, java, helper.read_bytes(), tuple(FILES), jar)
    with patch("synapse.core.semantics.java.run_helper") as run:
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root.parent))
        with pytest.raises(ValueError):
            javac_workspace(root, java=java, helper=helper, sources=tuple(FILES))
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        with pytest.raises(ValueError):
            javac_workspace(root, java=java, helper=root / "a/A.java", sources=tuple(FILES))
        with pytest.raises(ValueError):
            javac_workspace(root, java=root / "a/A.java", helper=helper, sources=tuple(FILES))
        for paths in (
            (),
            ("a/A.java", "a/A.java"),
            ("../outside.java",),
            (str(root / "a/A.java"),),
        ):
            with pytest.raises(ValueError):
                javac_workspace(root, java=java, helper=helper, sources=paths)
        build, sources = query.inputs()
        snap = snapshot(root, build)
        with pytest.raises(ValueError, match="changed"):
            query.export(snap, dict(sources, extra=b""), Event())
        jar.write_bytes(b"new")
        with pytest.raises(ValueError, match="changed"):
            query.export(snap, sources, Event())
        run.assert_not_called()


@pytest.mark.parametrize(
    "reply",
    ["", HEADER + ROW, "synapse-javac/1\t24\ndone", HEADER + "error\tcompiler.err.ref.ambiguous"],
)
def test_failed_incomplete_or_wrong_version(tmp_path: Path, reply: str) -> None:
    with pytest.raises(ValueError):
        _decode(snapshot(tmp_path), FILES, reply.encode())


def test_linked_files_are_not_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "A.java").write_bytes(SOURCE.encode())
    try:
        (root / "link.java").symlink_to(root / "A.java")
        (root / "lib.jar").write_bytes(b"jar")
        (root / "link.jar").symlink_to(root / "lib.jar")
    except OSError:
        pytest.skip("Symlinks unavailable")
    java = Path(sys.executable).resolve()
    with pytest.raises(ValueError):
        JavacCalls(root, java, b"helper", ("link.java",)).inputs()
    with pytest.raises(ValueError):
        JavacCalls(root, java, b"helper", ("A.java",), classpath=(root / "link.jar",)).inputs()
