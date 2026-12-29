"""An explicit semantic host cannot publish an obsolete workspace generation."""

from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from queue import Queue
from threading import Event
from time import monotonic, sleep

import pytest

from synapse.core.semantics import Evidence, Location, Snapshot, UnsupportedInputs
from synapse.core.watch import SemanticWorkspace

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]
SITE = Location("main.rs", 0, 3, (0, 0, 3))
KEY = SITE.file, SITE.start


def batch(snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
    return {KEY: (Evidence(snapshot, SITE, "reference", "foo", ()),)}


def project(
    root: Path, produce: Callable[[Snapshot, Mapping[str, bytes], Event], Batch] = batch
) -> SemanticWorkspace:
    root.mkdir()
    (root / "main.rs").write_text("foo()")
    (root / "dep.rs").write_text("fn foo() {}")
    (root / "build").write_text("host")

    def inputs() -> tuple[str, dict[str, bytes]]:
        return (root / "build").read_text(), {p.name: p.read_bytes() for p in root.glob("*.rs")}

    return SemanticWorkspace(root, provider="fixture", version="1", inputs=inputs, produce=produce)


def wait_until(ready: Callable[[], bool]) -> None:
    deadline = monotonic() + 5
    while not ready():
        assert monotonic() < deadline
        sleep(0.01)


def latest(host: SemanticWorkspace) -> Snapshot:
    wait_until(lambda: bool(host.at(*KEY)))
    (fact,) = host.at(*KEY)
    assert fact.snapshot == host.current()
    return fact.snapshot


def test_shell_reuses_only_current_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    sources = {"main.rs": b"foo()"}
    runs: list[Snapshot] = []

    def produce(snap: Snapshot, files: Mapping[str, bytes], cancel: Event) -> Batch:
        runs.append(snap)
        return batch(snap, files, cancel)

    def lookup(previous: SemanticWorkspace | None, version: str = "1") -> SemanticWorkspace:
        host = SemanticWorkspace(
            root,
            provider="fixture",
            version=version,
            inputs=lambda: ("test", sources),
            produce=produce,
        )
        host.analyze_once(previous)
        return host

    first = lookup(None)
    again = lookup(first)
    assert again.current() is runs[0] and len(runs) == 1
    sources["dep.rs"] = b"fn foo() {}"
    edited = lookup(again)
    assert edited.current() is runs[1] and not again.current()
    updated = lookup(edited, "2")
    assert updated.current() is runs[2]
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    assert lookup(updated, "2").current() is None and len(runs) == 3


@pytest.mark.parametrize("generated", [True, False])
def test_first_design_time_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, generated: bool
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    sources = {"App.cs": b"class App {}"}
    runs: list[Snapshot] = []

    def produce(snap: Snapshot, files: Mapping[str, bytes], cancel: Event) -> Batch:
        runs.append(snap)
        if len(runs) == 1:
            sources["obj/Debug/AssemblyInfo.cs" if generated else "App.cs"] = b"changed"
            raise ValueError("Inputs changed")
        return {}

    host = SemanticWorkspace(
        root, provider="Roslyn", version="1", inputs=lambda: ("app", sources), produce=produce
    )
    host.analyze_once()
    assert len(runs) == (2 if generated else 1)
    assert (host.current() is not None) == generated


def test_reconcile_without_events(tmp_path: Path) -> None:
    root = tmp_path / "project"
    host = project(root)
    with host.watch(events=False):
        first = latest(host)
        (root / "dep.rs").write_text("fn foo() -> i32 { 3 }")
        second = latest(host)
        assert second.hashes != first.hashes and second.generation != first.generation
        (root / "build").write_text("other")
        third = latest(host)
        assert third.build == "other" and third.generation != second.generation
        (root / "dep.rs").rename(root / "renamed.rs")
        fourth = latest(host)
        assert fourth.hashes != third.hashes
        host.invalidate()
        assert latest(host).generation != fourth.generation
        (root / "build").unlink()
        assert host.current() is None and host.error
        (root / "build").write_text("other")
        assert latest(host).generation != fourth.generation and host.error is None
        root.rename(tmp_path / "old")
        project(root)
        assert host.current() is None and host.error == "Workspace replaced"
    assert host.at(*KEY) == ()


def test_superseded_job_and_reverted_edit(tmp_path: Path) -> None:
    root = tmp_path / "project"
    starts: Queue[tuple[Snapshot, Event]] = Queue()
    release = Event()

    def delayed(snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        starts.put((snapshot, cancel))
        release.wait(5)
        return batch(snapshot, sources, cancel)

    host = project(root, delayed)
    with host.watch(events=False):
        original, cancel = starts.get(timeout=5)
        (root / "main.rs").write_text("bar()")
        assert cancel.wait(5)
        (root / "main.rs").write_text("foo()")
        assert host.current() is None
        release.set()
        recovered = latest(host)
        assert recovered.hashes == original.hashes and recovered.generation != original.generation


def test_changed_during_analysis_is_rejected_before_next_sweep(tmp_path: Path) -> None:
    root = tmp_path / "project"
    first: list[Snapshot] = []

    def race(snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        if not first:
            first.append(snapshot)
            (root / "dep.rs").write_text("fn foo() -> bool { true }")
        return batch(snapshot, sources, cancel)

    host = project(root, race)
    with host.watch(events=False):
        assert latest(host).hashes != first[0].hashes


def test_failure_reason_uses_exception_type(tmp_path: Path) -> None:
    failures = iter([ValueError("unsupported-inputs"), UnsupportedInputs("private project path")])

    def fail(snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        raise next(failures)

    host = project(tmp_path / "project", fail)
    with host.watch(events=False):
        wait_until(lambda: host.failure_reason == "analysis-failed")
        host.invalidate()
        wait_until(lambda: host.failure_reason == "unsupported-inputs")
        assert host.calls() is None


def test_backend_error_and_mismatched_response(tmp_path: Path) -> None:
    attempts = 0

    def flaky(snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise FileNotFoundError("missing provider")
        if attempts == 2:
            snapshot = replace(snapshot, build="other")
        return batch(snapshot, sources, cancel)

    host = project(tmp_path / "project", flaky)
    with host.watch(events=False):
        wait_until(lambda: host.error == "missing provider")
        assert host.current() is None
        host.invalidate()
        wait_until(lambda: host.error == "Mismatched semantic batch")
        assert host.at(*KEY) == ()
        host.invalidate()
        assert latest(host).build == "host" and attempts == 3


def test_membership_is_withdrawn_on_failed_and_superseded_exports(tmp_path: Path) -> None:
    started, release = Event(), Event()
    build = "initial"

    def produce(
        snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> tuple[Batch, frozenset[str]]:
        if snapshot.build == "slow":
            started.set()
            assert release.wait(5)
        if snapshot.build == "failed":
            raise ValueError("failed export")
        return {}, frozenset({snapshot.build + ".cs"})

    host = SemanticWorkspace(
        tmp_path,
        provider="fixture",
        version="1",
        produce=produce,
        inputs=lambda: (build, {"initial.cs": b"", "slow.cs": b"", "final.cs": b""}),
    )
    with host.watch(events=False):
        wait_until(lambda: host.calls() is not None)
        first = host.calls()
        assert first and first.selected_files == frozenset({"initial.cs"})
        build = "slow"
        assert started.wait(5)
        assert host.calls() is None
        build = "failed"
        release.set()
        wait_until(lambda: host.error == "failed export")
        assert host.calls() is None and host.current() is None
        build = "final"
        wait_until(lambda: host.calls() is not None)
        last = host.calls()
        assert last and last.selected_files == frozenset({"final.cs"})
        assert last.snapshot.generation != first.snapshot.generation


def test_stop_cancels_running_provider(tmp_path: Path) -> None:
    started = Event()
    cancelled = Event()

    def pending(snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        started.set()
        if cancel.wait(5):
            cancelled.set()
        return batch(snapshot, sources, cancel)

    host = project(tmp_path / "project", pending)
    with host.watch(events=False):
        assert started.wait(5)
        with pytest.raises(RuntimeError, match="already running"), host.watch():
            pytest.fail("Second monitor started")
    assert cancelled.is_set() and host.current() is None and host.at(*KEY) == ()
