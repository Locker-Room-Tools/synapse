"""Admission and deterministic concurrent withdrawal for explicit JavaCompile exports."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from synapse.core.watch import SemanticWorkspace, gradle_workspace

TASK = ":compileJava"
HEADER = b"synapse-javac/1\t25.0.1\n"
RUN = "synapse.core.semantics.java.run_helper"


@pytest.fixture
def record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    work = tmp_path.resolve()
    root = work / "project"
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    java = work / "jdk/bin/java"
    java.parent.mkdir(parents=True)
    java.touch()
    java.with_name("javac").touch()
    (work / "helper").write_bytes(b"fixture")
    source = root / "src/App.java"
    source.parent.mkdir(parents=True)
    source.write_text("class App {}")
    dep = root / "dep.jar"
    with ZipFile(dep, "w") as archive:
        archive.writestr("Input.class", b"fixture")
    scripts = {}
    for name in ("settings.gradle", "build.gradle"):
        (root / name).touch()
        scripts[name] = sha256(b"").hexdigest()
    outputs = [
        str(root / "build" / s)
        for s in (
            "classes",
            "generated",
            "headers",
            "tmp/compileJava/previous-compilation-data.bin",
        )
    ]
    options = dict(
        source="25",
        target="25",
        release=None,
        encoding="UTF-8",
        args=["-proc:none"],
        providers=0,
        processors=[],
        boot=[],
        sourcepath=[],
        fork=False,
        incremental=False,
        inferModules=False,
        debug=True,
        debugLevel=None,
        deprecation=False,
        warnings=True,
        verbose=False,
        failOnError=True,
        extensions=None,
    )
    data = dict(
        task=TASK,
        jdk=str(java.parent.parent),
        javac=str(java.with_name("javac")),
        runtime="25.0.1",
        vendor="Homebrew",
        language=25,
        sources=[str(source)],
        classpath=[str(dep)],
        hashes={str(p): sha256(p.read_bytes()).hexdigest() for p in (source, dep)},
        clean=True,
        outputs=outputs,
        destination=outputs[0],
        generated=outputs[1],
        headers=outputs[2],
        options=options,
    )
    return dict(
        format="synapse-gradle/1",
        root=str(root),
        completed=[TASK],
        data=data,
        scripts=scripts,
        inventory=["src/App.java"],
    )


def monitor(record: dict[str, Any], digest: str | None = None) -> SemanticWorkspace:
    root = Path(record["root"])
    work = root.parent
    raw = json.dumps(record).encode()
    export = work / "active.json"
    export.write_bytes(raw)
    return gradle_workspace(
        root,
        java=work / "jdk/bin/java",
        helper=work / "helper",
        task=TASK,
        export=export,
        digest=digest or sha256(raw).hexdigest(),
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("release", 11),
        ("args", ["-proc:none", "-parameters"]),
        ("processors", ["processor"]),
        ("fork", True),
        ("incremental", True),
        ("sourcepath", ["src"]),
        ("inferModules", True),
        ("encoding", None),
        ("debug", 1),
        ("unknown", False),
    ],
)
def test_reject_options(record: dict[str, Any], field: str, value: object) -> None:
    record["data"]["options"][field] = value
    with patch(RUN) as run, pytest.raises(ValueError):
        monitor(record)
    run.assert_not_called()


@pytest.mark.parametrize(
    "key",
    [
        "task",
        "jdk",
        "javac",
        "runtime",
        "outputs",
        "options",
        "hashes",
        "classpath",
        "sources",
        "generated",
        "headers",
        "clean",
    ],
)
def test_incomplete(record: dict[str, Any], key: str) -> None:
    del record["data"][key]
    with patch(RUN) as run, pytest.raises(ValueError):
        monitor(record)
    run.assert_not_called()


def test_grant_pin_and_runtime(record: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    with patch(RUN, return_value=HEADER.replace(b"25.0.1", b"25.0.2")) as run:
        with pytest.raises(ValueError, match="runtime"):
            monitor(record)
        run.reset_mock()
        with pytest.raises(ValueError):
            monitor(record, "bad")
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(Path(record["root"]).parent))
        with pytest.raises(ValueError):
            monitor(record)
        run.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [
        "failed",
        "duplicate",
        "dirty",
        "shadow",
        "manifest",
        "inventory",
        "source",
        "script",
        "jdk",
        pytest.param(
            "linked", marks=pytest.mark.skipif(os.name == "nt", reason="symlink permissions")
        ),
        "output",
        "hash",
    ],
)
def test_bad_inputs(record: dict[str, Any], change: str) -> None:
    root = Path(record["root"])
    data = record["data"]
    if change == "failed":
        record["completed"] = []
    elif change == "duplicate":
        data["classpath"] *= 2
    elif change == "dirty":
        data["clean"] = False
    elif change == "shadow":
        data["classpath"].insert(0, str(root / "build/classes"))
        data["hashes"][data["classpath"][0]] = "directory"
    elif change == "manifest":
        dep = root / "dep.jar"
        with ZipFile(dep, "a") as jar:
            jar.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0")
        data["hashes"][str(dep)] = sha256(dep.read_bytes()).hexdigest()
    elif change == "inventory":
        (root / "src/Extra.java").touch()
    elif change == "source":
        (root / "src/App.java").write_text("class Changed {}")
    elif change == "script":
        (root / "build.gradle").write_text("changed")
    elif change == "jdk":
        data["jdk"] = str(root)
    elif change == "linked":
        dep = root / "dep.jar"
        dep.rename(root / "other.jar")
        dep.symlink_to(root / "other.jar")
    elif change == "output":
        data["outputs"].pop()
    else:
        data["hashes"].clear()
    with patch(RUN) as run, pytest.raises(ValueError):
        monitor(record)
    run.assert_not_called()


def test_export_location_and_ambiguous_json(record: dict[str, Any]) -> None:
    root = Path(record["root"])
    work = root.parent
    raw = json.dumps(record).replace("{", '{"root":"other",', 1).encode()
    with patch(RUN) as run:
        for path, reason in ((root / "export", "external"), (work / "export", "Duplicate")):
            path.write_bytes(raw)
            with pytest.raises(ValueError, match=reason):
                gradle_workspace(
                    root,
                    java=work / "jdk/bin/java",
                    helper=work / "helper",
                    task=TASK,
                    export=path,
                    digest=sha256(raw).hexdigest(),
                )
        run.assert_not_called()


def replace_export(path: Path, raw: bytes) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.replace(path)


def test_replace_during_capture(record: dict[str, Any]) -> None:
    root = Path(record["root"])
    export = root.parent / "active.json"
    read = Path.read_bytes
    entered, release = Event(), Event()

    def paused(path: Path) -> bytes:
        result = read(path)
        if path.name == "App.java":
            entered.set()
            assert release.wait(5)
        return result

    with patch(RUN) as run, patch.object(Path, "read_bytes", paused), ThreadPoolExecutor(1) as pool:
        future = pool.submit(monitor, record)
        try:
            assert entered.wait(5)
            raw = read(export)
            replace_export(export, b"{")
            replace_export(export, raw)
        finally:
            release.set()
        with pytest.raises(ValueError, match="during capture"):
            future.result(timeout=5)
        run.assert_not_called()


def test_revoke_during_analysis(record: dict[str, Any]) -> None:
    export = Path(record["root"]).parent / "active.json"
    entered, release, finished = Event(), Event(), Event()

    def helper(*args: object, **kwargs: object) -> bytes:
        if args[-1] == "SynapseJavac":
            return HEADER
        entered.set()
        assert release.wait(5)
        finished.set()
        return HEADER + b"done\n"

    with patch(RUN, side_effect=helper):
        host = monitor(record)
        with host.watch(events=False):
            try:
                assert entered.wait(5)
                raw = export.read_bytes()
                replace_export(export, b"{")
            finally:
                release.set()
            assert finished.wait(5)
            deadline = monotonic() + 5
            while not host.error:
                assert host.calls() is None and monotonic() < deadline
                sleep(0.01)
            assert host.current() is None and host.calls() is None
            replace_export(export, raw)
            while not (active := host.current()):
                assert monotonic() < deadline, host.error
                sleep(0.01)
            replace_export(export, raw)
            assert host.calls() is None or host.current() != active
        assert host.current() is None
