"""Indexed Python module binding evidence must converge under both incremental writers."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from textwrap import dedent

import pytest

from synapse.core.indexing import index_workspace
from synapse.core.watch.reconcile import reconcile_workspace
from synapse.core.workspace import db_path


def _write(root: Path, sources: dict[str, str]) -> None:
    for relative, source in sources.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dedent(source).lstrip("\n"), encoding="utf-8")


@contextmanager
def _read(workspace: Path) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(f"{db_path(workspace).as_uri()}?mode=ro", uri=True)) as db:
        yield db


def _calls(workspace: Path, caller: str = "consumer.py") -> list[tuple[str, str, str | None]]:
    with _read(workspace) as db:
        return db.execute(
            """
            SELECT coalesce(r.to_qualified_name, r.to_name), r.resolution,
                   s.file_path || ":" || s.name
            FROM relations AS r LEFT JOIN symbols AS s ON s.id = r.to_symbol_id
            WHERE r.from_file_path = ? AND r.usage_kind = "invocation"
            ORDER BY r.start_line, r.start_byte_col
            """,
            (caller,),
        ).fetchall()


def test_indexed_import_aliases_and_reexports_use_source_locations(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "src/pkg/__init__.py": "from .facade import renamed as run",
            "src/pkg/facade.py": "from .impl import start as renamed",
            "src/pkg/impl.py": "def start(): ...",
            "other.py": "def start(): ...",
            "src/pkg/consumer.py": """
            from . import run
            from .impl import start as direct
            import pkg.impl
            import pkg.impl as impl
            π = 0; run()
            def use():
                direct()
                pkg.impl.start()
                impl.start()
            class Consumer:
                def use(self):
                    run()
        """,
        },
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path, "src/pkg/consumer.py") == [
        (expression, "scoped", "src/pkg/impl.py:start")
        for expression in ("run", "direct", "pkg.impl.start", "impl.start", "run")
    ]


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_import_updates_match_clean_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    writer: str,
) -> None:
    root = tmp_path / "workspace"
    _write(
        root,
        {
            "consumer.py": "from pkg import run as invoke\ninvoke()",
            "src/pkg/__init__.py": "from .facade import run",
            "src/pkg/facade.py": "from .impl import start as run",
            "src/pkg/impl.py": "def start(): ...\ndef stop(): ...",
            "unrelated.py": "def start(): ...",
        },
    )

    def assert_parity(expected: tuple[str, str, str | None]) -> None:
        if writer == "watch":
            reconcile_workspace(root)
        else:
            index_workspace(root)
        with monkeypatch.context() as clean:
            clean.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "clean-data"))
            index_workspace(root, force=True)
            clean_calls = _calls(root)
        assert _calls(root) == clean_calls == [expected]

    index_workspace(root)
    start = ("invoke", "scoped", "src/pkg/impl.py:start")
    stop = ("invoke", "scoped", "src/pkg/impl.py:stop")
    unresolved = ("invoke", "unresolved", None)
    assert _calls(root) == [start]

    _write(root, {"src/pkg/facade.py": "from .impl import stop as run"})
    assert_parity(stop)
    _write(root, {"src/pkg/impl.py": "def start(): ...\ndef stop(): ...\nstop = start"})
    assert_parity(unresolved)
    _write(root, {"src/pkg/impl.py": "def start(): ...\ndef stop(): ..."})
    assert_parity(stop)

    _write(root, {"consumer.py": "from pkg import run as call_it\ncall_it()"})
    assert_parity(("call_it", "scoped", "src/pkg/impl.py:stop"))
    _write(root, {"consumer.py": "from pkg import run as invoke\ninvoke()"})
    assert_parity(stop)

    _write(root, {"pkg.py": "def run(): ..."})
    assert_parity(unresolved)
    (root / "pkg.py").unlink()
    assert_parity(stop)
    _write(root, {"consumer_mutator.py": "import pkg.impl as backend\nbackend.stop = dynamic"})
    assert_parity(unresolved)
    (root / "consumer_mutator.py").unlink()
    assert_parity(stop)
    _write(root, {"consumer_mutator.py": "from pkg import impl as backend\nbackend.stop = dynamic"})
    assert_parity(unresolved)
    (root / "consumer_mutator.py").unlink()
    assert_parity(stop)
    _write(root, {"consumer_mutator.py": "import pkg\npkg.impl = dynamic"})
    assert_parity(unresolved)
    (root / "consumer_mutator.py").unlink()
    assert_parity(stop)

    _write(root, {"src/pkg/facade.py": "from . import run"})
    assert_parity(unresolved)
    _write(root, {"src/pkg/facade.py": "from .impl import start as run"})
    assert_parity(start)

    (root / "src/pkg/impl.py").unlink()
    assert_parity(unresolved)
    _write(root, {"src/pkg/impl/__init__.py": "def start(): ..."})
    assert_parity(("invoke", "scoped", "src/pkg/impl/__init__.py:start"))

    _write(root, {".synapseignore": "/src/pkg/impl/"})
    assert_parity(unresolved)
    (root / ".synapseignore").unlink()
    assert_parity(("invoke", "scoped", "src/pkg/impl/__init__.py:start"))


@pytest.mark.parametrize(
    "consumer",
    [
        "from impl import start as run\ndef use(run): run()",
        "from impl import start as run\ndef use():\n run()\n run = other",
        "from impl import start as run\ndef use():\n global run\n run = other\n run()",
        "from impl import start as run\nrun = other\nrun()",
        "if condition:\n from impl import start as run\nrun()",
        "from impl import start as run\nfrom unknown import *\nrun()",
        "from impl import start as run\n[run() for run in callable_values]",
        "from impl import start as run\n(lambda run: run())(other)",
        "import impl as api\ndef use(api): api.start()",
        "import impl as api\napi.start = replacement\napi.start()",
        'import impl as api\nsetattr(api, "start", replacement)\napi.start()',
        "run()\nfrom impl import start as run",
    ],
)
def test_unsupported_bindings_do_not_add_import_proofs(tmp_path: Path, consumer: str) -> None:
    _write(tmp_path, {"consumer.py": consumer, "impl.py": "def start(): ..."})
    index_workspace(tmp_path)
    assert all(resolution != "scoped" for _, resolution, _ in _calls(tmp_path))


def test_external_imports_keep_existing_heuristic_evidence(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "consumer.py": "from external import helper\nhelper()",
            "unrelated.py": "def helper(): ...",
        },
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [("helper", "unique-name", "unrelated.py:helper")]


@pytest.mark.filterwarnings("error::SyntaxWarning")
def test_source_syntax_warnings_do_not_interrupt_indexing(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "consumer.py": "from impl import start as run\nrun()",
            "impl.py": 'def start(): return "\\q"',
        },
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [("run", "scoped", "impl.py:start")]


def test_module_functions_bind_by_location_despite_workspace_duplicates(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "consumer.py": """
                def use():
                    return run()
                def run(): ...
                async def fetch(): ...
                async def get():
                    return await fetch()
                class Worker:
                    def run(self):
                        return run()
                π = 0; run()
            """,
            "other.py": "def run(): ...\nasync def fetch(): ...",
        },
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [
        (name, "scoped", f"consumer.py:{name}") for name in ("run", "fetch", "run", "run")
    ]


@pytest.mark.parametrize(
    "source",
    [
        "run()\ndef run(): ...",
        "def run(): ...\ndef run(): ...\nrun()",
        "@decorate\ndef run(): ...\nrun()",
        "if enabled:\n def run(): ...\nrun()",
        "def run(): ...\nif enabled: run = other\nrun()",
        "def run(): ...\ndel run\nrun()",
        "def run(): ...\nfrom external import *\nrun()",
        "def run(): ...\nfrom external import run\nrun()",
        "def run(): ...\ndef use(run): run()",
        "def run(): ...\ndef use():\n run()\n run = other",
        "def run(): ...\ndef use():\n if flag: import other as run\n run()",
        "def run(): ...\ndef use():\n from other import run\n run()",
        "def run(): ...\ndef use():\n global run\n run = other\n run()",
        "def run(): ...\ndef use():\n def run(): ...\n run()",
        "def run(): ...\ndef outer(run):\n def inner(): run()",
        "def run(): ...\nclass C:\n def use(self, run): run()",
        "def run(): ...\n[run() for run in values]",
        "def run(): ...\n(lambda run: run())(other)",
        'def run(): ...\nexec("run = other")\nrun()',
        "def run(): ...\nrun.attr()",
        "class run: ...\nrun()",
    ],
)
def test_unsupported_bindings_do_not_prove_a_module_function(tmp_path: Path, source: str) -> None:
    _write(tmp_path, {"consumer.py": source})
    index_workspace(tmp_path)
    calls = _calls(tmp_path)
    assert calls
    assert all(resolution not in {"scoped", "exact"} for _, resolution, _ in calls)


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_module_call_proofs_follow_local_and_external_edits(tmp_path: Path, writer: str) -> None:
    caller = "src/pkg/__init__.py"
    module = "def run(): ...\ndef use(): return run()"
    _write(tmp_path, {caller: module, "other.py": "def run(): ..."})
    index_workspace(tmp_path)
    scoped = [("run", "scoped", f"{caller}:run")]
    ambiguous = [("run", "ambiguous", None)]
    assert _calls(tmp_path, caller) == scoped

    def refresh() -> list[tuple[str, str, str | None]]:
        if writer == "watch":
            reconcile_workspace(tmp_path)
        else:
            index_workspace(tmp_path)
        return _calls(tmp_path, caller)

    _write(tmp_path, {caller: module.replace("use()", "use(run)")})
    assert refresh() == ambiguous
    _write(tmp_path, {caller: module})
    assert refresh() == scoped
    _write(tmp_path, {"patch.py": "import pkg\npkg.run = other"})
    assert refresh() == ambiguous
    (tmp_path / "patch.py").unlink()
    assert refresh() == scoped
    _write(tmp_path, {"src/pkg/run.py": "value = 1"})
    assert refresh() == ambiguous
    (tmp_path / "src/pkg/run.py").unlink()
    assert refresh() == scoped


def test_class_suite_keeps_its_own_binding(tmp_path: Path) -> None:
    _write(tmp_path, {"consumer.py": "def run(): ...\nclass C:\n run = other\n run()"})
    index_workspace(tmp_path)
    with _read(tmp_path) as db:
        calls = db.execute(
            """
            SELECT s.qualified_name FROM relations r JOIN symbols s ON s.id = r.to_symbol_id
            WHERE r.usage_kind = 'invocation'
            """
        ).fetchall()
    assert calls == [("C.run",)]


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_module_mutations_through_aliases_invalidate_unchanged_callers(
    tmp_path: Path, writer: str
) -> None:
    _write(tmp_path, {"consumer.py": "def run(): return 1\ndef use(): return run()"})
    index_workspace(tmp_path)
    scoped = [("run", "scoped", "consumer.py:run")]
    heuristic = [("run", "unique-name", "consumer.py:run")]
    assert _calls(tmp_path) == scoped

    def refresh() -> list[tuple[str, str, str | None]]:
        if writer == "watch":
            reconcile_workspace(tmp_path)
        else:
            index_workspace(tmp_path)
        return _calls(tmp_path)

    for patch in (
        "import consumer\nsetattr(consumer, 'run', replacement)",
        "import consumer as api\ndelattr(api, 'run')",
        "import builtins as b\nimport consumer\nb.setattr(consumer, 'run', replacement)",
        "from builtins import delattr as remove\nimport consumer\nremove(consumer, 'run')",
        "import consumer\nmodule = consumer\nmodule.run = replacement",
        "import consumer as api\nmodule = api\nother = module\nmodule = other\ndel other.run",
        "def change():\n import consumer as api\n api.run = replacement",
    ):
        _write(tmp_path, {"patch.py": f"def replacement(): return 2\n{patch}"})
        assert refresh() == heuristic, patch
        (tmp_path / "patch.py").unlink()
        assert refresh() == scoped, patch


_REGISTRY = """
    def register():
        def attach(fn):
            registry.append(fn)
            return fn
        return attach
"""
_ENDPOINT = "from registry import register as route\n@route()\ndef start(): ..."


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_imported_registration_follows_factory_edits(tmp_path: Path, writer: str) -> None:
    _write(
        tmp_path,
        {
            "registry.py": _REGISTRY,
            "impl.py": _ENDPOINT,
            "other.py": "def start(): ...",
            "consumer.py": """
                from impl import start as run
                def use(patch, other):
                    patch.setattr(other, "status", 1)
                    run()
                def shadowed(run): run()
            """,
        },
    )
    index_workspace(tmp_path)

    def bindings() -> list[tuple[str, str | None]]:
        return [
            (resolution, target) for call, resolution, target in _calls(tmp_path) if call == "run"
        ]

    scoped = [("scoped", "impl.py:start"), ("unresolved", None)]
    unresolved = [("unresolved", None)] * 2
    assert bindings() == scoped
    refresh = reconcile_workspace if writer == "watch" else index_workspace
    for invalid in (
        _REGISTRY.replace("return fn", "return wrapped(fn)"),
        _REGISTRY.replace("registry.append(fn)", "registry.append(fn := other)"),
        _REGISTRY.replace("registry.append(fn)", "registry.append((yield fn))"),
        _REGISTRY.replace("def attach", "@wrap\n        def attach"),
        _REGISTRY.replace("return attach", "return other"),
    ):
        _write(tmp_path, {"registry.py": invalid})
        refresh(tmp_path)
        assert bindings() == unresolved
        _write(tmp_path, {"registry.py": _REGISTRY})
        refresh(tmp_path)
        assert bindings() == scoped


@pytest.mark.parametrize(
    "patch",
    [
        'patch.setattr(impl, "start", replacement)',
        'patch.setattr(other, "impl", replacement)',
        'patch.delattr(impl, "start")',
        'patch.setattr(other, "run", replacement)',
        'patch.setattr(registry, "register", replacement)',
        "patch.setattr(other, name, replacement)",
        'patch.setattr("impl.start", replacement)',
        'patch.setattr(lookup(), "other", replacement)',
        'patch.setattr(impl, "__dict__", replacement)',
        'patch.setattr(other, "status", 1)\nrun = replacement',
        'patch.setattr(other, "status", 1)\nexec(code)',
    ],
)
def test_attribute_patch_cannot_prove_a_shadowed_import(tmp_path: Path, patch: str) -> None:
    _write(
        tmp_path,
        {
            "registry.py": _REGISTRY,
            "impl.py": _ENDPOINT,
            "consumer.py": f"import impl, registry\n{patch}\nfrom impl import start as run\nrun()",
        },
    )
    index_workspace(tmp_path)
    name, resolution, target = _calls(tmp_path)[-1]
    assert name == "run" and resolution not in {"scoped", "exact"} and target != "impl.py:start"


@pytest.mark.parametrize(
    "endpoint",
    [
        _ENDPOINT.replace("@route()", "route = other\n@route()"),
        _ENDPOINT.replace("@route()", "@wrap\n@route()"),
        _ENDPOINT.replace("@route()", "@route"),
        _ENDPOINT + "\nstart = other",
    ],
)
def test_decorated_import_requires_an_unshadowed_factory_and_target(
    tmp_path: Path, endpoint: str
) -> None:
    _write(
        tmp_path,
        {
            "registry.py": _REGISTRY,
            "impl.py": endpoint,
            "consumer.py": "from impl import start as run\nrun()",
        },
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [("run", "unresolved", None)]


def test_literal_patch_blocks_plain_imports_and_reexports(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "impl.py": "def start(): ...",
            "facade.py": "from impl import start",
            "consumer.py": """
            import impl
            from impl import start as run
            from facade import start as forwarded
            patch.setattr(other, "status", 1)
            run()
            impl.start()
            forwarded()
        """,
        },
    )
    index_workspace(tmp_path)
    _, direct, qualified, indirect = _calls(tmp_path)
    assert direct == ("run", "scoped", "impl.py:start")
    assert qualified[1] not in {"scoped", "exact"}
    assert indirect[1] not in {"scoped", "exact"}


def test_package_submodule_calls_follow_aliases_and_literal_patches(tmp_path: Path) -> None:
    caller = "src/pkg/consumer.py"
    _write(
        tmp_path,
        {
            "src/pkg/__init__.py": "",
            "src/pkg/impl.py": _ENDPOINT,
            "src/registry.py": _REGISTRY,
            "other.py": "def start(): ...",
            caller: """
                from pkg import impl
                from . import impl as api
                def use(monkeypatch):
                    monkeypatch.setattr("pkg.other.value", 1)
                    monkeypatch.setattr(api, "other", 2)
                    impl.start()
                    api.start()
                def shadowed(api): api.start()
            """,
        },
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path, caller)[-3:] == [
        ("impl.start", "scoped", "src/pkg/impl.py:start"),
        ("api.start", "scoped", "src/pkg/impl.py:start"),
        ("api.start", "ambiguous", None),
    ]


@pytest.mark.parametrize(
    "patch",
    [
        'patch.setattr(api, "start", replacement)',
        'patch.setattr("pkg.impl.start", replacement)',
        'patch.setattr("consumer.api", replacement)',
        'patch.setattr("pkg.impl", replacement)',
        'patch.delattr("external.pkg")',
        'patch.setattr("registry.register", replacement)',
        'patch.setattr("pkg..other", replacement)',
        'patch.setattr("pkg.__dict__.other", replacement)',
        'patch.setattr(f"pkg.{name}", replacement)',
        "patch.setattr(api, name, replacement)",
        "api = other",
    ],
)
def test_patched_submodule_calls_remain_unproven(tmp_path: Path, patch: str) -> None:
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/impl.py": _ENDPOINT,
            "registry.py": _REGISTRY,
            "consumer.py": f"from pkg import impl as api\n{patch}\napi.start()",
        },
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path)[-1][1] not in {"scoped", "exact"}


def test_implicit_package_attribute_hides_submodule(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/__name__.py": "def start(): ...",
            "consumer.py": "from pkg import __name__ as api\napi.start()",
        },
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path)[0][1] not in {"scoped", "exact"}


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_submodule_changes_refresh_unchanged_importers(tmp_path: Path, writer: str) -> None:
    _write(
        tmp_path,
        {
            "consumer.py": "from pkg import impl as api\napi.start()",
            "pkg/__init__.py": "",
            "other.py": "def start(): ...",
        },
    )
    index_workspace(tmp_path)
    refresh = reconcile_workspace if writer == "watch" else index_workspace
    scoped = [("api.start", "scoped", "pkg/impl.py:start")]
    assert _calls(tmp_path)[0][1] not in {"scoped", "exact"}
    _write(tmp_path, {"pkg/impl.py": "def start(): ..."})
    refresh(tmp_path)
    assert _calls(tmp_path) == scoped
    for path, source in (
        ("pkg/__init__.py", "impl = replacement"),
        ("pkg/__init__.py", "from other import start as impl"),
        ("pkg/__init__.py", "def __getattr__(name): return replacement"),
        ("pkg/impl.py", "def start(): ...\nstart = other"),
        ("pkg/impl/__init__.py", "def start(): ..."),
        ("mutator.py", "from pkg import impl as alias\nalias.start = other"),
    ):
        target = tmp_path / path
        prior = target.read_text() if target.exists() else None
        _write(tmp_path, {path: source})
        refresh(tmp_path)
        assert _calls(tmp_path)[0][1] not in {"scoped", "exact"}
        if prior is None:
            target.unlink()
        else:
            target.write_text(prior)
        refresh(tmp_path)
        assert _calls(tmp_path) == scoped
    (tmp_path / "pkg/impl.py").unlink()
    refresh(tmp_path)
    assert _calls(tmp_path)[0][1] not in {"scoped", "exact"}


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_literal_module_patch_rechecks_imports(tmp_path: Path, writer: str) -> None:
    _write(tmp_path, {"pkg/__init__.py": "", "pkg/impl.py": "def start(): ..."})
    source = "import sys\nfrom pkg.impl import start as run\n"
    _write(tmp_path, {"consumer.py": source + "run()"})
    index_workspace(tmp_path)
    unrelated = 'monkeypatch.setitem(sys.modules, "_winapi", other)'
    for patch in (
        unrelated,
        'monkeypatch.setitem(sys.modules, "pkg", other)',
        'monkeypatch.setitem(sys.modules, "run", other)',
        'monkeypatch.setitem(sys.modules, "start", other)',
        'monkeypatch.setitem(sys.modules, "pkg.impl", other)',
        'monkeypatch.setitem(sys.modules, "unrelated.child", other)',
        "monkeypatch.setitem(sys.modules, key, other)",
        'patch.setitem(sys.modules, "other", other)',
        'monkeypatch.setitem(sys.modules, "_winapi", other)\nmodules = sys.modules',
        unrelated,
    ):
        _write(tmp_path, {"consumer.py": source + patch + "\nrun()"})
        (index_workspace if writer == "index" else reconcile_workspace)(tmp_path)
        calls = _calls(tmp_path)
        assert calls[-1][0] == "run"
        if patch == unrelated:
            assert calls[-1] == ("run", "scoped", "pkg/impl.py:start")
        else:
            assert calls[-1][1] not in {"scoped", "exact"}
        index_workspace(tmp_path, force=True)
        assert _calls(tmp_path) == calls
