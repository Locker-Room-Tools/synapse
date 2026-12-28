"""A host can approve one fixed pair without enabling implicit discovery."""

import os
from collections.abc import Mapping
from pathlib import Path
from queue import Queue
from threading import Event
from unittest.mock import patch

import pytest

from synapse.core.semantics import Evidence, Snapshot
from synapse.core.watch import PathOwners, SemanticWorkspace, approved_workspace, project_workspace
from synapse.core.watch.project import _inputs
from synapse.core.watch.typescript import Project

PAIR = ("go.mod", "tsconfig.json")
TRUST = "SYNAPSE_TRUSTED_WORKSPACE"


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve() / "module"
    root.mkdir()
    for name in PAIR:
        (root / name).touch()
    monkeypatch.setenv(TRUST, str(root))
    return root


def test_independent_manifest_scopes(root: Path) -> None:
    entries = (*PAIR, "Cargo.toml", "pyrightconfig.json", "App.csproj")
    for name in entries[2:]:
        (root / name).touch()
    with patch("synapse.core.watch.project._provider", return_value=None) as probe:
        for names in (entries, entries[::-1]):
            group = approved_workspace(root, names)
            assert group and set(group.owners) == {
                "go",
                "rust",
                "python",
                "csharp",
                "typescript",
                "tsx",
                "javascript",
            }
            assert {call.args[1] for call in probe.call_args_list} == set(entries)
            probe.reset_mock()
        group = approved_workspace(root, ("go.mod",))
        assert group and group.owners == {"go": None}
        probe.assert_called_once_with(root, "go.mod", paired=True)


def test_only_valid_selection_and_exact_grant(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with patch("synapse.core.watch.project._provider") as probe:
        assert project_workspace(root) is None
        for invalid in (
            (),
            ("go.mod", "go.work"),
            ("go.mod", "go.mod"),
            ("../go.mod", "tsconfig.json"),
            (*PAIR, "jsconfig.json"),
        ):
            assert approved_workspace(root, invalid) is None
        for grant in ("", str(root.parent), str(root / "child")):
            monkeypatch.setenv(TRUST, grant)
            assert approved_workspace(root, PAIR) is None
        probe.assert_not_called()


def test_rust_pair_requires_trust_and_rechecks_lockfile(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pair = ("tsconfig.json", "Cargo.toml")
    (root / "go.mod").unlink()
    (root / "Cargo.toml").touch()
    lock = root / "Cargo.lock"
    lock.touch()
    with patch("synapse.core.watch.project._provider", return_value=None) as probe:
        assert project_workspace(root) is None
        monkeypatch.setenv(TRUST, str(root.parent))
        assert approved_workspace(root, pair) is None
        probe.assert_not_called()
        monkeypatch.setenv(TRUST, str(root))
        group = approved_workspace(root, pair)
        assert group and set(group.owners) == {"rust", "typescript", "tsx", "javascript"}
        for name in pair:
            probe.assert_any_call(root, name, paired=True)
            assert name in _inputs(root, name, paired=True)
    lock.unlink()
    with pytest.raises(ValueError, match="Cargo.lock"):
        _inputs(root, "Cargo.toml", paired=True)
    assert "tsconfig.json" in _inputs(root, "tsconfig.json", paired=True)


def test_approved_csharp_entry_is_exact_and_rechecked(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = "Api/Api.csproj"
    project = root / entry
    project.parent.mkdir()
    project.touch()
    with patch("synapse.core.watch.project._provider", return_value=None) as probe:
        assert project_workspace(root) is None
        for invalid in ("../App.csproj", "/App.csproj", "Api/../Api/Api.csproj"):
            assert approved_workspace(root, (invalid,)) is None
        assert approved_workspace(root, (entry, "Other.csproj")) is None
        assert approved_workspace(root, (None,)) is None  # type: ignore[arg-type]
        monkeypatch.setenv(TRUST, str(root.parent))
        assert approved_workspace(root, (entry,)) is None
        probe.assert_not_called()
        monkeypatch.setenv(TRUST, str(root))
        group = approved_workspace(root, (entry,))
        assert group and group.owners == {"csharp": None}
        probe.assert_called_once_with(root, entry, paired=True)
        assert _inputs(root, entry, paired=True) == {entry: b""}
        project.unlink()
        with pytest.raises(ValueError):
            _inputs(root, entry, paired=True)


@pytest.mark.skipif(os.name == "nt", reason="Requires symlinks")
@pytest.mark.parametrize("linked_directory", [True, False])
def test_linked_csharp_entry_cannot_select_an_external_project(
    root: Path, linked_directory: bool
) -> None:
    (root.parent / "App.csproj").touch()
    if linked_directory:
        (root / "Api").symlink_to(root.parent, target_is_directory=True)
    else:
        (root / "Api").mkdir()
        (root / "Api/App.csproj").symlink_to(root.parent / "App.csproj")
    with patch("synapse.core.watch.project._provider") as probe:
        group = approved_workspace(root, ("Api/App.csproj",))
        assert group and group.owners == {"csharp": None}
        probe.assert_not_called()


def test_overlap_blocks_both_before_probing(root: Path) -> None:
    with (
        patch("synapse.core.watch.project.TS_LANGUAGES", ("go", "tsx")),
        patch("synapse.core.watch.project._provider") as probe,
    ):
        group = approved_workspace(root, PAIR)
        assert group and group.owners == {"go": None, "tsx": None}
        probe.assert_not_called()


def test_missing_owner_retains_claim(root: Path) -> None:
    (root / "go.mod").unlink()
    with patch("synapse.core.watch.project._provider", return_value=None) as probe:
        group = approved_workspace(root, PAIR[::-1])
        assert group and group.owners == {
            "go": None,
            "typescript": None,
            "tsx": None,
            "javascript": None,
        }
        probe.assert_called_once_with(root, "tsconfig.json", paired=True)


@pytest.mark.skipif(os.name != "posix", reason="POSIX discovery and symlinks")
def test_capture_still_checks_own_boundary(root: Path) -> None:
    for name in PAIR:
        assert name in _inputs(root, name, paired=True)
        with pytest.raises(ValueError):
            _inputs(root, name)
    assert "tsconfig.json" in Project.scan(root, paired=True).tree
    nested = root / "child"
    nested.mkdir()
    (nested / "tsconfig.json").touch()
    with pytest.raises(ValueError, match="Nested"):
        Project.scan(root, paired=True)
    with pytest.raises(ValueError, match="nested"):
        _inputs(root, "tsconfig.json", paired=True)
    (root / "go.mod").unlink()
    (root / "go.mod").symlink_to(root / "tsconfig.json")
    with pytest.raises(ValueError):
        _inputs(root, "go.mod", paired=True)


def test_cancel_every_owner_before_join(root: Path) -> None:
    started: Queue[Event] = Queue()
    released: Queue[bool] = Queue()
    tokens: list[Event] = []

    def pending(
        snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        started.put(cancel)
        if cancel.wait(10):
            released.put(all(token.wait(3) for token in tokens))
        return {}

    def monitor(*languages: str) -> SemanticWorkspace:
        return SemanticWorkspace(
            root,
            provider=languages[0],
            version="1",
            path_languages=languages,
            inputs=lambda: ("build", {"file": b""}),
            produce=pending,
        )

    go, ts = monitor("go"), monitor("typescript", "tsx")
    group = PathOwners(root, {"go": go, "typescript": ts, "tsx": ts})
    with group.watch(events=False):
        tokens.extend(started.get(timeout=5) for _ in range(2))
    assert released.get(timeout=1) and released.get(timeout=1)
    assert go.current() is ts.current() is None
    with ts.watch(events=False):
        with pytest.raises(RuntimeError, match="already running"), group.watch(events=False):
            pytest.fail("partial startup")
        assert not go._running and ts._running


def _monitor(root: Path, *languages: str) -> SemanticWorkspace:
    return SemanticWorkspace(
        root,
        provider="fixture",
        version="1",
        path_languages=languages,
        inputs=lambda: ("build", {"file": b""}),
        produce=lambda snapshot, sources, cancel: {},
    )


def test_host_monitors_require_the_same_trusted_root(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    java = _monitor(root, "java")
    with patch("synapse.core.watch.project._provider") as probe:
        for host in (_monitor(root.parent, "java"), _monitor(root)):
            assert approved_workspace(root, PAIR, monitors=(host,)) is None
        assert approved_workspace(root, ("pom.xml",), monitors=(java,)) is None
        assert approved_workspace(root, ("go.mod", "go.mod"), monitors=(java,)) is None
        monkeypatch.delenv(TRUST)
        assert approved_workspace(root, PAIR, monitors=(java,)) is None
        monkeypatch.setenv(TRUST, str(root))
        root.rename(root.parent / "old")
        root.mkdir()
        assert approved_workspace(root, PAIR, monitors=(java,)) is None
        probe.assert_not_called()


def test_withdrawn_grant_during_probe_rejects_all_owners(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def withdraw(*args: object, **kwargs: object) -> None:
        monkeypatch.delenv(TRUST)

    with patch("synapse.core.watch.project._provider", side_effect=withdraw) as probe:
        assert approved_workspace(root, PAIR, monitors=(_monitor(root, "java"),)) is None
        probe.assert_called_once()


def test_explicit_monitor_does_not_discover_unapproved_manifests(root: Path) -> None:
    java = _monitor(root, "java")
    ts = _monitor(root, "typescript", "tsx", "javascript")
    with patch("synapse.core.watch.project._provider", return_value=ts) as probe:
        single = approved_workspace(root, (), monitors=(java,))
        assert single and single.owners == {"java": java}
        group = approved_workspace(root, ("tsconfig.json",), monitors=(java,))
        assert group and group.owners == {
            "java": java,
            "typescript": ts,
            "tsx": ts,
            "javascript": ts,
        }
        probe.assert_called_once_with(root, "tsconfig.json", paired=True)
    with java.watch(events=False):
        with pytest.raises(RuntimeError, match="already running"), group.watch(events=False):
            pytest.fail("partial startup")
        assert not ts._running and java._running


def test_overlap_blocks_whole_claim_before_probe_but_keeps_other_owners(root: Path) -> None:
    java = _monitor(root, "java")
    conflict = _monitor(root, "tsx", "other")
    with patch("synapse.core.watch.project._provider") as probe:
        group = approved_workspace(root, ("tsconfig.json",), monitors=(java, conflict))
        assert group and group.owners == {
            "typescript": None,
            "tsx": None,
            "javascript": None,
            "other": None,
            "java": java,
        }
        duplicate = approved_workspace(root, (), monitors=(java, _monitor(root, "java")))
        assert duplicate and duplicate.owners == {"java": None}
        probe.assert_not_called()


def test_sibling_go_owners_reserve_unavailable_modules(root: Path) -> None:
    alpha = _monitor(root, "go")
    beta = _monitor(root, "go")
    modules = {"alpha": alpha, "beta": beta}
    group = PathOwners(root, {}, go_modules=modules)
    modules.clear()
    assert group.path_languages == ("go",)
    assert group.owner_for("go", "alpha/sub/file.go") is alpha
    assert group.owner_for("go", "beta/sub/file.go") is beta
    assert group.owner_for("python", "alpha/file.py") is None
    for path in ("alpha", "alpha2/file.go", "alpha/../beta/file.go", "alpha/sub\\file.go"):
        assert group.owner_for("go", path) is None
    missing = PathOwners(root, {}, go_modules={"alpha": None, "beta": beta})
    assert missing.owner_for("go", "alpha/file.go") is None
    assert missing.owner_for("go", "beta/file.go") is beta


def test_sibling_go_owners_require_disjoint_claims(root: Path) -> None:
    a, b = _monitor(root, "go"), _monitor(root, "go")
    with pytest.raises(ValueError):
        PathOwners(root, {"go": None}, go_modules={"a": a, "b": b})
    for invalid in (
        {"a": a, "b": b, "c": None},
        {"a": a, "b": a},
        {"a": a, "a/b": b},
        {"a": a, "b": _monitor(root.parent, "go")},
        {"a": a, "b": _monitor(root, "python")},
    ):
        with pytest.raises(ValueError):
            PathOwners(root, {}, go_modules=invalid)


def test_sibling_go_grants_are_explicit_and_disjoint(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entries = ("alpha/go.mod", "beta/go.mod")
    (root / "alpha").mkdir()
    (root / entries[0]).touch()
    with patch("synapse.core.watch.project._provider", return_value=_monitor(root, "go")) as probe:
        for bad in (
            ("alpha/go.mod", "ALPHA/go.mod"),
            ("../go.mod",),
            ("./go.mod",),
            (".git/go.mod",),
            ("alpha/beta/go.mod",),
            ("alpha\\beta/go.mod",),
            ("C:/go.mod",),
            ("alpha/go.mod", "go.mod"),
            ("go.work", "beta/go.mod"),
            (*entries, "gamma/go.mod"),
            (*entries, "tsconfig.json"),
        ):
            assert approved_workspace(root, bad) is None
        assert approved_workspace(root, entries, monitors=(_monitor(root, "go"),)) is None
        monkeypatch.delenv(TRUST)
        assert approved_workspace(root, entries) is None
        probe.assert_not_called()
        monkeypatch.setenv(TRUST, str(root))
        group = approved_workspace(root, entries)
        assert group and group.go_modules == {"alpha": probe.return_value, "beta": None}
        probe.assert_called_once_with(root, entries[0], paired=True)


def test_go_module_capture_does_not_follow_links(root: Path) -> None:
    outside = root.parent / "outside"
    outside.mkdir()
    (outside / "go.mod").touch()
    try:
        (root / "alias").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Symlinks unavailable")
    with patch("synapse.core.watch.project._provider") as probe:
        group = approved_workspace(root, ("alias/go.mod",))
        assert group and group.go_modules == {"alias": None}
        probe.assert_not_called()
    with pytest.raises(ValueError):
        _inputs(root, "alias/go.mod", paired=True)


def test_go_module_capture_excludes_other_builds(root: Path) -> None:
    module = root / "alpha"
    module.mkdir()
    entry = "alpha/go.mod"
    (root / entry).write_text("module alpha\n")
    (root / "outside.go").touch()
    (module / "sub").mkdir()
    (module / "sub/main.go").touch()
    assert set(_inputs(root, entry, paired=True)) == {entry, "alpha/sub/main.go"}
    for name in ("sub/go.mod", "go.work"):
        (module / name).touch()
        with pytest.raises(ValueError, match="independent"):
            _inputs(root, entry, paired=True)
        (module / name).unlink()
    (root / entry).write_text("module alpha\nreplace local => ../beta\n")
    with pytest.raises(ValueError, match="replacements"):
        _inputs(root, entry, paired=True)


def test_delayed_go_result_cannot_restore_a_withdrawn_module(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.core.semantics import GoProducer
    from synapse.core.watch.project import _go_workspace
    from tests.core.watch.test_semantic import wait_until

    started: Queue[Event] = Queue()
    release = Event()

    def delayed(
        producer: GoProducer, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> tuple[dict[tuple[str, int], tuple[Evidence, ...]], frozenset[str]]:
        if producer.prefix == "alpha/":
            started.put(cancel)
            assert release.wait(5)
        return {}, frozenset()

    monkeypatch.setattr(GoProducer, "export", delayed)
    hosts: dict[str, SemanticWorkspace | None] = {}
    info = b'{"Protocol":"synapse-go/1","Compiler":"go1","GOOS":"linux","GOARCH":"amd64"}'
    with patch("synapse.core.watch.project._probe", return_value=info):
        for name in ("alpha", "beta"):
            (root / name).mkdir()
            entry = f"{name}/go.mod"
            (root / entry).write_text(f"module {name}\n")
            hosts[name] = _go_workspace(root, root.parent / "helper", manifest=entry, paired=True)
    group = PathOwners(root, {}, go_modules=hosts)
    a, b = hosts.values()
    assert a and b
    with group.watch(events=False):
        try:
            cancel = started.get(timeout=5)
            wait_until(lambda: b.current() is not None)
            before = b.current()
            assert before is not None
            (root / "alpha/go.mod").unlink()
            assert cancel.wait(5)
        finally:
            release.set()
        assert a._pending is not None
        a._pending.result(timeout=5)
        assert a.calls() is None and b.current() == before
        monkeypatch.delenv(TRUST)
        assert b.current() is None
