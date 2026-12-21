"""Exercise an explicit local producer without installing an analyzer or Node."""

import json
import os
import sqlite3
import sys
from collections.abc import Mapping
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest

from synapse.core.index import SymbolIndex, hash_source, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.semantics import RustProducer, Snapshot
from synapse.core.semantics.rust import Batch, Sites, _sites
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

FILE = "unusual.rs"
RAW = "fn a() { /* 🌍 */ b(); } fn b() { a(); }\r\n".encode()
BUILD = json.dumps({"cargo": {"target": "fixture", "cfgs": []}})
SOURCES = {FILE: RAW, "Cargo.toml": b'[package]\nname="test"\nversion="0.1.0"\n'}
unix = pytest.mark.skipif(
    os.name != "posix", reason="Executable fixture scripts use POSIX shebangs"
)


@pytest.fixture
def project(tmp_path: Path) -> Snapshot:
    root = tmp_path / "cargo"
    root.mkdir()
    for file, raw in SOURCES.items():
        (root / file).write_bytes(raw)
    assert not index_workspace(root).failed_files
    return Snapshot.capture(
        root, SOURCES, provider="rust-analyzer", version="fixture", build=BUILD, generation="one"
    )


def script(path: Path, code: str) -> Path:
    path.write_text(
        f"#!{sys.executable}\nimport os,sys,time,json\nfrom pathlib import Path\n" + code
    )
    path.chmod(0o700)
    return path


def test_indexed_owners_on_one_line(project: Snapshot) -> None:
    assert _sites(project.root, SOURCES, {FILE: hash_source(RAW)}) == {
        FILE: {
            RAW.index(b"b();"): (0, RAW.index(b"a()")),
            RAW.index(b"a();"): (0, RAW.index(b"fn b") + 3),
        }
    }
    assert (
        _sites(project.root, SOURCES | {FILE: RAW + b" "}, {FILE: hash_source(RAW + b" ")}) is None
    )


def test_missing_tool_and_build_identity(project: Snapshot, tmp_path: Path) -> None:
    producer = RustProducer(tmp_path / "absent", tmp_path / "node", tmp_path)
    cancelled = Event()
    cancelled.set()
    assert producer(project, SOURCES, cancelled) == {}
    with pytest.raises(ValueError, match="target"):
        producer(replace(project, build="{}"), SOURCES, Event())
    with pytest.raises(FileNotFoundError):
        producer(project, SOURCES, Event())
    with pytest.raises(ValueError, match="manifest changed"):
        producer(project, SOURCES | {"Cargo.toml": b"old"}, Event())


@unix
@pytest.mark.parametrize(
    ("features", "flag"),
    [(["client/accelerate"], "--features=client/accelerate"), ("all", "--all-features")],
)
def test_rejected_features_prevent_export(
    project: Snapshot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    features: list[str] | str,
    flag: str,
) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    cargo = script(
        tools / "cargo",
        """
Path("args").write_text(json.dumps(sys.argv[1:]))
sys.exit(101)
""",
    )
    monkeypatch.setenv("PATH", str(cargo.parent) + os.pathsep + os.environ["PATH"])
    build = json.loads(BUILD)
    build["cargo"].update(features=features, noDefaultFeatures=True)
    producer = RustProducer(tmp_path / "absent", tmp_path / "node", tmp_path)
    with pytest.raises(RuntimeError, match="Cargo feature selection failed"):
        producer(replace(project, build=json.dumps(build)), SOURCES, Event())
    assert json.loads((project.root / "args").read_text()) == [
        "metadata",
        "--format-version=1",
        "--frozen",
        "--filter-platform=fixture",
        "--no-default-features",
        flag,
    ]


@unix
@pytest.mark.slow
def test_export_waits_for_watched_edit_and_addition(
    project: Snapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("watchfiles")
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    monkeypatch.setenv("SYNAPSE_SHARED_WATCH", "1")
    root = project.root
    pending = Event()
    exports: list[Snapshot] = []

    async def export(
        self: RustProducer, snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> Batch:
        exports.append(snap)
        return {}

    def observe(
        path: Path, sources: Mapping[str, bytes], expected: Mapping[str, str]
    ) -> Sites | None:
        result = _sites(path, sources, expected)
        if result is None:
            pending.set()
        return result

    def inputs() -> tuple[str, dict[str, bytes]]:
        return BUILD, {"Cargo.toml": SOURCES["Cargo.toml"]} | {
            p.name: p.read_bytes() for p in root.glob("*.rs")
        }

    monkeypatch.setattr(RustProducer, "_export", export)
    monkeypatch.setattr("synapse.core.semantics.rust._sites", observe)
    host = SemanticWorkspace(
        root,
        provider=project.provider,
        version=project.version,
        inputs=inputs,
        produce=RustProducer(root, root, root),
    )

    def published(count: int) -> None:
        deadline = monotonic() + 8
        while (calls := host.calls()) is None:
            assert not host.error and monotonic() < deadline, host.error
            sleep(0.02)
        assert calls.snapshot == exports[-1]
        assert dict(calls.excluded) == {"unavailable": count}

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch(events=False):
            published(2)
            for name, count in ((FILE, 2), ("extra.rs", 4)):
                pending.clear()
                with closing(sqlite3.connect(db_path(root))) as writer:
                    writer.execute("BEGIN IMMEDIATE")
                    (root / "save.tmp").write_bytes(RAW + b"\n")
                    (root / "save.tmp").replace(root / name)
                    assert pending.wait(3) and host.calls() is None
                    writer.rollback()
                published(count)
            (root / "extra.rs").unlink()
            published(2)
            assert len(exports) == 4
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


def test_cancel_pending_index_and_do_not_retry_analyzer_errors(
    project: Snapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = project.root
    (root / FILE).write_bytes(RAW + b"\n")
    attempts: list[str] = []
    started = Event()
    build = BUILD

    async def export(
        self: RustProducer, snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> Batch:
        attempts.append(snap.build)
        started.set()
        if "failure" in snap.build:
            raise ValueError("invalid output")
        return {}

    monkeypatch.setattr(RustProducer, "_export", export)
    host = SemanticWorkspace(
        root,
        provider=project.provider,
        version=project.version,
        inputs=lambda: (build, SOURCES | {FILE: (root / FILE).read_bytes()}),
        produce=RustProducer(root, root, root),
    )
    with host.watch(events=False):
        assert started.wait(3)
        assert host.current() is None
        build = BUILD.replace("fixture", "failure")
        deadline = monotonic() + 4
        while host.error is None:
            assert monotonic() < deadline
            sleep(0.02)
        assert host.error == "invalid output"
        sleep(0.45)
        assert attempts == [BUILD, build]
        started.clear()
        build = BUILD
        assert started.wait(3)
    assert host.calls() is None and len(attempts) == 3


@unix
@pytest.mark.slow
def test_missing_analyzer_keeps_structural_watcher(
    project: Snapshot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("watchfiles")
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    monkeypatch.setenv("SYNAPSE_SHARED_WATCH", "1")
    root = project.root
    host = SemanticWorkspace(
        root,
        provider=project.provider,
        version=project.version,
        inputs=lambda: (BUILD, {p: (root / p).read_bytes() for p in SOURCES}),
        produce=RustProducer(tmp_path / "absent", tmp_path / "node", tmp_path),
    )
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        handle = symbol_handle(reads.list_symbols_for_file(FILE)[0].id)
    request = InspectRequest((handle,), focus="source")
    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch(events=False):
            deadline = monotonic() + 8
            while host.error is None:
                assert monotonic() < deadline
                sleep(0.02)
            assert "absent" in host.error
            (root / "save.tmp").write_bytes(RAW.replace(b"b();", b"let edited = 1;"))
            (root / "save.tmp").replace(root / FILE)
            while "let edited" not in inspect_symbols(index, request, workspace_root=root):
                assert monotonic() < deadline
                sleep(0.025)
            assert host.calls() is None
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


@unix
def test_invalid_decoder(project: Snapshot, tmp_path: Path) -> None:
    analyzer = script(
        tmp_path / "analyzer",
        """assert os.environ["CARGO_NET_OFFLINE"]=="true"
assert sys.argv[1]=="scip"
Path(sys.argv[sys.argv.index("--output")+1]).write_bytes(b"scip")
""",
    )
    decoder = script(
        tmp_path / "decoder",
        """assert Path(sys.argv[-2]).read_bytes()==b"scip"
Path(sys.argv[-1]).write_bytes(b'{"documents":[]}')
""",
    )
    with pytest.raises(ValueError, match="Invalid SCIP"):
        RustProducer(analyzer, decoder, tmp_path)(project, SOURCES, Event())


def document(root: Path) -> str:
    return json.dumps(
        dict(
            metadata=dict(
                toolInfo=dict(name="rust-analyzer", version="fixture"),
                projectRoot=root.as_uri(),
                textDocumentEncoding="UTF8",
            ),
            documents=[
                dict(
                    relativePath=FILE,
                    language="rust",
                    positionEncoding="UTF8CodeUnitOffsetFromLineStart",
                    occurrences=[
                        dict(symbol="b", range=[0, offset, offset + 1], symbolRoles=role)
                        for offset, role in [(RAW.index(b"b();"), 0), (RAW.index(b"fn b") + 3, 1)]
                    ],
                )
            ],
        )
    )


@unix
def test_invalid_lsp_envelope(project: Snapshot, tmp_path: Path) -> None:
    analyzer = script(
        tmp_path / "analyzer",
        """if len(sys.argv)>1:
    Path(sys.argv[sys.argv.index("--output")+1]).write_bytes(b"scip")
else:
    sys.stdin.buffer.readline()
    sys.stdout.buffer.write(b"Content-Length: 2\\r\\n\\r\\n{}")
""",
    )
    decoder = script(
        tmp_path / "decoder", f"Path(sys.argv[-1]).write_text({document(project.root)!r})"
    )
    with pytest.raises(ValueError, match="Invalid LSP envelope"):
        RustProducer(analyzer, decoder, tmp_path)(project, SOURCES, Event())


@unix
@pytest.mark.parametrize("stage", ["scip", "lsp"])
def test_refresh_and_shutdown_reap_analyzer(project: Snapshot, tmp_path: Path, stage: str) -> None:
    root = project.root
    analyzer = script(
        tmp_path / "analyzer",
        f"""if len(sys.argv)>1 and {stage!r}=="lsp":
    config=Path(sys.argv[sys.argv.index("--config-path")+1]).read_text()
    Path("settings").write_text(config)
    Path(sys.argv[sys.argv.index("--output")+1]).write_bytes(b"scip")
    sys.exit(0)
if len(sys.argv)==1:
    header=sys.stdin.buffer.readline()
    assert sys.stdin.buffer.readline()==b"\\r\\n"
    msg=json.loads(sys.stdin.buffer.read(int(header.split(b":")[1])))
    assert msg["params"]["initializationOptions"]==json.loads(Path("settings").read_text())
with Path("pids").open("a") as out:
    print(os.getpid(),file=out)
time.sleep(20)
""",
    )
    decoder = script(tmp_path / "decoder", f"Path(sys.argv[-1]).write_text({document(root)!r})")
    build = BUILD
    host = SemanticWorkspace(
        root,
        provider=project.provider,
        version=project.version,
        inputs=lambda: (build, SOURCES),
        produce=RustProducer(analyzer, decoder, tmp_path),
    )

    def wait_for_pid(n: int) -> int:
        deadline = monotonic() + 6
        path = root / "pids"
        while not path.exists() or len(path.read_text().splitlines()) < n:
            assert host.error is None and monotonic() < deadline, host.error
            sleep(0.02)
        return int(path.read_text().splitlines()[n - 1])

    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        handle = symbol_handle(reads.list_symbols_for_file(FILE)[0].id)
    request = InspectRequest((handle,), focus="source")
    before = inspect_symbols(index, request, workspace_root=root)
    with host.watch(events=False):
        first = wait_for_pid(1)
        build = BUILD.replace("fixture", "other")
        second = wait_for_pid(2)
        assert host.current() is None
        with pytest.raises(ProcessLookupError):
            os.kill(first, 0)
        assert inspect_symbols(index, request, workspace_root=root) == before
    with pytest.raises(ProcessLookupError):
        os.kill(second, 0)
    assert host.calls() is None


def test_cold_index_waits_without_creating_database(tmp_path: Path) -> None:
    assert _sites(tmp_path, SOURCES, {FILE: hash_source(RAW)}) is None
    assert not db_path(tmp_path).exists()


@unix
def test_managed_default_validates_frozen_workspace_before_export(
    project: Snapshot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "external"
    target.mkdir()
    tools = tmp_path / "tools"
    tools.mkdir()
    script(
        tools / "cargo",
        """
assert sys.argv[1:] == ["metadata", "--format-version=1", "--frozen", "--filter-platform=fixture"]
assert os.environ["CARGO_NET_OFFLINE"] == "true"
assert os.environ["RUSTUP_AUTO_INSTALL"] == "0"
target = os.environ["CARGO_TARGET_DIR"]
assert os.environ["CARGO_BUILD_BUILD_DIR"] == target
root = Path.cwd()
assert Path(target) == root.parent / "external"
targets = [dict(src_path=str(root / "not-captured.rs"))]
package = dict(source=None, manifest_path=str(root / "Cargo.toml"), targets=targets)
print(json.dumps(dict(workspace_root=str(root),target_directory=target,packages=[package])))
""",
    )
    monkeypatch.setenv("PATH", str(tools) + os.pathsep + os.environ["PATH"])
    producer = RustProducer(tmp_path / "absent", tmp_path / "node", tmp_path, target)
    with pytest.raises(ValueError, match="Untracked local Cargo input"):
        producer(project, SOURCES, Event())
