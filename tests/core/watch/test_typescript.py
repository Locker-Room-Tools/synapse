"""Lifecycle and read boundaries for compiler-selected TypeScript inputs."""

import os
import sys
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

import pytest

from synapse.core.semantics import TypeScriptCalls
from synapse.core.watch import approved_workspace, project_workspace
from synapse.core.watch.typescript import MAX_BYTES, Project, TypeScriptWorkspace, opened
from synapse.core.workspace import data_root

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX descriptor-relative discovery")
OK = b'{"version":"6.0.3","calls":[]}'


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path.resolve() / "module"
    (root / "node_modules").mkdir(parents=True)
    (root / "tsconfig.json").write_text("{}")
    (root / "package.json").write_text("{}")
    (root / "main.ts").write_text("first")
    with (root / "node_modules/data.bin").open("wb") as stream:
        stream.truncate(MAX_BYTES)
    return root


def wait(ready: Callable[[], bool]) -> None:
    deadline = monotonic() + 5
    while not ready():
        assert monotonic() < deadline
        sleep(0.01)


def test_jsconfig_requires_one_root_config(root: Path) -> None:
    config = "jsconfig.json"
    (root / "tsconfig.json").rename(root / config)
    (root / "node_modules/jsconfig.json").touch()
    assert Project.scan(root, config).exceeds_capture_limit()
    with pytest.raises(ValueError):
        Project.scan(root, paired=True)
    (root / "tsconfig.json").touch()
    with pytest.raises(ValueError):
        Project.scan(root, config)


def test_large_selector_requires_capability(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    helper = data_root() / "typescript/calls.cjs"
    compiler = helper.parent / "node_modules/typescript/lib/typescript.js"
    compiler.parent.mkdir(parents=True)
    helper.touch()
    compiler.touch()
    with (
        patch("synapse.core.watch.project._probe") as probe,
        patch("synapse.core.watch.project.which", return_value=sys.executable),
        patch("synapse.core.watch.project._inputs", side_effect=AssertionError),
    ):
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root.parent))
        assert project_workspace(root) is None
        probe.assert_not_called()
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        for unsupported in (b"synapse-typescript/2", b"synapse-typescript/discover/1 5.0"):
            probe.return_value = unsupported
            assert project_workspace(root) is None
        probe.return_value = b"synapse-typescript/discover/1 6.0.3"
        host = project_workspace(root)
        assert isinstance(host, TypeScriptWorkspace)
        assert host.path_languages == ("typescript", "tsx", "javascript")
        assert probe.call_args.args[-1] == "--discover-info"


def test_paired_discovery_survives_missing_go_helper(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "go.mod").write_text("module local")
    helper = data_root() / "typescript/calls.cjs"
    compiler = helper.parent / "node_modules/typescript/lib/typescript.js"
    compiler.parent.mkdir(parents=True)
    helper.touch()
    compiler.touch()

    def discover(
        base: Path, tree: Mapping[str, bool], read: Callable[[str], str], cancel: Event
    ) -> bytes:
        read("tsconfig.json")
        read("main.ts")
        return b'{"version":"6.0.3","calls":[],"programFiles":["main.ts"]}'

    with (
        patch("synapse.core.watch.project.which", return_value=sys.executable),
        patch(
            "synapse.core.watch.project._probe", return_value=b"synapse-typescript/discover/1 6.0.3"
        ),
        patch.object(TypeScriptCalls, "discover", side_effect=discover),
    ):
        group = approved_workspace(root, ("tsconfig.json", "go.mod"))
        assert group and group.owners["go"] is None
        host = group.owners["typescript"]
        assert isinstance(host, TypeScriptWorkspace) and group.owners["tsx"] is host
        once = approved_workspace(root, ("tsconfig.json",))
        assert once and (single := once.owners["typescript"])
        single.analyze_once()
        assert single.current()
        with group.watch(events=False):
            wait(lambda: bool(host.current()))
            (root / "tsconfig.json").unlink()
            assert host.current() is None
            assert single.current() is None
        assert host.calls() is None


@pytest.mark.parametrize("filename", ["view.tsx", "entry.js"])
def test_source_counts_towards_capture_limit(root: Path, filename: str) -> None:
    (root / "node_modules/data.bin").unlink()
    assert not Project.scan(root).exceeds_capture_limit()
    with (root / filename).open("wb") as stream:
        stream.truncate(MAX_BYTES)
    assert Project.scan(root).exceeds_capture_limit()
    (root / "view.jsx").touch()
    with pytest.raises(ValueError, match="Unsupported"):
        Project.scan(root)


def test_inventory_counts_empty_dirs_and_caps_required_bytes(root: Path) -> None:
    (root / "empty").mkdir()
    assert Project.scan(root).tree["empty"]
    with (root / "tsconfig.json").open("wb") as stream:
        stream.truncate(MAX_BYTES)
    with pytest.raises(ValueError, match="configuration"):
        Project.scan(root)
    for i in range(2044):
        (root / str(i)).touch()
    with pytest.raises(ValueError, match="entry limit"):
        Project.scan(root)


def test_replacement_during_read(root: Path) -> None:
    project = Project.scan(root)
    with pytest.raises(ValueError, match="Unknown"):
        project.read("../source.ts", MAX_BYTES)
    with pytest.raises(ValueError, match="limit"):
        project.read("node_modules/data.bin", MAX_BYTES - 1)

    @contextmanager
    def swap(path: Path) -> Iterator[int]:
        with opened(path) as fd:
            if not (root.parent / "original").exists():
                root.rename(root.parent / "original")
                root.mkdir()
                path.write_bytes(b"first")
            yield fd

    with (
        patch("synapse.core.watch.typescript.opened", swap),
        pytest.raises(ValueError, match="Replaced"),
    ):
        project.read("main.ts", MAX_BYTES)


def test_parent_link_swapped_after_scan(root: Path) -> None:
    project = Project.scan(root)
    folder = root / "node_modules"
    outside = root.parent / "outside"
    folder.rename(outside)
    folder.symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        project.read("node_modules/data.bin", MAX_BYTES)
    with pytest.raises(ValueError, match="Linked"):
        Project.scan(root)


def test_superseded_job_cannot_publish(root: Path) -> None:
    started, cancelled, restarted, release = Event(), Event(), Event(), Event()

    def delayed(
        base: Path, tree: Mapping[str, bool], read: Callable[[str], str], cancel: Event
    ) -> bytes:
        read("tsconfig.json")
        if read("main.ts") == "first":
            started.set()
            assert cancel.wait(5)
            cancelled.set()
        else:
            restarted.set()
            assert release.wait(5)
        return b'{"version":"6.0.3","calls":[],"programFiles":["main.ts"]}'

    host = TypeScriptWorkspace(root, TypeScriptCalls(root, root, root))
    with patch.object(TypeScriptCalls, "discover", side_effect=delayed), host.watch(events=False):
        assert started.wait(5)
        assert host.calls() is None and host.error is None and host.failure_reason == "pending"
        (root / "main.ts").write_text("second")
        assert cancelled.wait(5) and restarted.wait(5)
        assert not host.calls() and not host.current()
        assert host.error is None and host.failure_reason == "pending"
        release.set()
        wait(lambda: bool(host.current()))
        calls = host.calls()
        assert calls and calls.selected_files == frozenset({"main.ts"})
        (root / "main.ts").write_text("third")
        assert not host.current() and not host.calls()


def test_unread_program_file_blocks_publication(root: Path) -> None:
    def discover(
        base: Path, tree: Mapping[str, bool], read: Callable[[str], str], cancel: Event
    ) -> bytes:
        read("tsconfig.json")
        if read("main.ts") == "first":
            return b'{"version":"6.0.3","calls":[],"programFiles":["package.json"]}'
        return OK

    host = TypeScriptWorkspace(root, TypeScriptCalls(root, root, root))
    with patch.object(TypeScriptCalls, "discover", side_effect=discover), host.watch(events=False):
        wait(lambda: host.error == "Invalid TypeScript program files")
        assert host.calls() is None
        (root / "main.ts").write_text("fixed")
        wait(lambda: bool(host.current()))
        calls = host.calls()
        assert calls and calls.selected_files is None


@pytest.mark.parametrize(("fault", "attempts"), [(RuntimeError, 2), (ValueError, 1)])
def test_retry_limit_then_repair(root: Path, fault: type[Exception], attempts: int) -> None:
    def discover(
        base: Path, tree: Mapping[str, bool], read: Callable[[str], str], cancel: Event
    ) -> bytes:
        read("tsconfig.json")
        if read("main.ts") == "first":
            raise fault("unavailable")
        return OK

    host = TypeScriptWorkspace(root, TypeScriptCalls(root, root, root))
    with (
        patch.object(TypeScriptCalls, "discover", side_effect=discover) as worker,
        host.watch(events=False),
    ):
        wait(lambda: host.error == "TypeScript discovery failed")
        assert host.failure_reason == "analysis-failed"
        for _ in range(5):
            assert host.calls() is None
            sleep(0.06)
        assert worker.call_count == attempts
        (root / "main.ts").write_text("fixed")
        wait(lambda: bool(host.current()))
        assert worker.call_count == attempts + 1


def test_transient_exit_recovers_without_edit(root: Path) -> None:
    def discover(
        base: Path, tree: Mapping[str, bool], read: Callable[[str], str], cancel: Event
    ) -> bytes:
        read("tsconfig.json")
        if worker.call_count == 1:
            raise RuntimeError("exited")
        return OK

    host = TypeScriptWorkspace(root, TypeScriptCalls(root, root, root))
    with (
        patch.object(TypeScriptCalls, "discover", side_effect=discover) as worker,
        host.watch(events=False),
    ):
        wait(lambda: bool(host.current()))
        assert worker.call_count == 2


def test_shutdown_reaps_waiting_compiler(root: Path) -> None:
    helper = root.parent / "blocked.py"
    pidfile = root.parent / "pid"
    helper.write_text(
        "import os, pathlib, time\n"
        "pathlib.Path('pid').write_text(str(os.getpid()))\n"
        "time.sleep(60)\n"
    )
    query = TypeScriptCalls(Path(sys.executable).resolve(), helper, helper)
    host = TypeScriptWorkspace(root, query)
    with host.watch(events=False):
        wait(lambda: pidfile.exists() and bool(pidfile.read_text()))
        pid = int(pidfile.read_text())
        start = monotonic()
    assert monotonic() - start < 5
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert not host.current()
