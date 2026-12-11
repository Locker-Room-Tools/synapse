"""Indexed Python import evidence must converge under both incremental writers."""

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
