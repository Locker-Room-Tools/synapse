import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path
from textwrap import dedent

import pytest

from research.python_imports import LocalImports, _compare


def _write(root: Path, sources: dict[str, str]) -> None:
    for path, source in sources.items():
        destination = root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(dedent(source).lstrip("\n"), encoding="utf-8")


def test_direct_imports_relative_aliases_and_reexports(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "pkg/__init__.py": "from .facade import renamed as run",
            "pkg/facade.py": "from .impl import start as renamed",
            "pkg/impl.py": "def start(): ...",
            "pkg/consumer.py": """
            from . import run
            from .impl import start as direct
            import pkg.impl
            import pkg.impl as impl
            def use():
                run()
                direct()
                pkg.impl.start()
                impl.start()
            class Consumer:
                def use(self):
                    run()
        """,
            "collision.py": "def start(): ...",
        },
    )
    calls = list(LocalImports(tmp_path).calls())
    assert [call.expression for call in calls] == [
        ("run",),
        ("direct",),
        ("pkg", "impl", "start"),
        ("impl", "start"),
        ("run",),
    ]
    assert {(call.target.path, call.target.line, call.target.name) for call in calls} == {
        (tmp_path / "pkg/impl.py", 1, "start"),
    }


@pytest.mark.parametrize(
    "consumer",
    [
        "from impl import start\ndef use(start): start()",
        "from impl import start\ndef use():\n start()\n start = other",
        "from impl import start\ndef use():\n import other as start\n start()",
        "from impl import start\ndef use():\n global start\n start = other\n start()",
        "from impl import start\nstart = other\nstart()",
        "from impl import start\ndel start\nstart()",
        "from impl import start\nmatch obj:\n case {'a': start}: start()",
        "from impl import start\ntry: fail()\nexcept Exception as start: start()",
        "if condition:\n from impl import start\nstart()",
        "try:\n from impl import start\nexcept ImportError: pass\nstart()",
        "from impl import start\nfrom unknown import *\nstart()",
        "from external.impl import start\nstart()",
        "from impl import missing as start\nstart()",
        "from impl import start\n[ start() for start in callable_values ]",
        "from impl import start\n(lambda start: start())(other)",
        "import impl as api\ndef use(api): api.start()",
        "import impl as api\napi.start = replacement\napi.start()",
        "import impl as api\nsetattr(api, 'start', replacement)\napi.start()",
        "import impl as api\napi.__dict__['start'] = replacement\napi.start()",
        "start()\nfrom impl import start",
        "from impl import start\nobj.start()",
        "from impl import start\nother()['start']()",
    ],
)
def test_shadow_dynamic_and_unrelated_calls_abstain(tmp_path: Path, consumer: str) -> None:
    _write(tmp_path, {"consumer.py": consumer, "impl.py": "def start(): ..."})
    assert list(LocalImports(tmp_path).calls()) == []


@pytest.mark.parametrize(
    "sources",
    [
        {"a.py": "from b import start", "b.py": "from a import start"},
        {"a.py": "@decorate\ndef start(): ..."},
        {"a.py": "def start(): ...\nstart = other"},
        {"a.py": "def start(): ...", "mutator.py": "import a\na.start = replacement"},
        {"a.py": "def start(): ...", "a/__init__.py": "def start(): ..."},
        {
            "a/__init__.py": "from .impl import start",
            "a/impl.py": "def start(): ...",
            "a/start.py": "",
        },
    ],
)
def test_reexport_unknown_or_unstable_target_abstains(
    tmp_path: Path,
    sources: dict[str, str],
) -> None:
    _write(tmp_path, {**sources, "consumer.py": "from a import start\nstart()"})
    assert list(LocalImports(tmp_path).calls()) == []


def test_comparison_uses_byte_columns_and_checks_source_snapshot(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {"consumer.py": "from impl import start\nπ = 0; start()", "impl.py": "def start(): ..."},
    )
    index = tmp_path / "index.sqlite"
    with closing(sqlite3.connect(index)) as db:
        db.executescript(
            """
            CREATE TABLE files (id, path, language, content_hash);
            CREATE TABLE symbols (file_path, start_line, name, id, container_id, kind, language);
            CREATE TABLE relations (file_id, from_file_path, start_line, start_byte_col,
                to_qualified_name, to_name, resolution, to_symbol_id, usage_kind);
            INSERT INTO symbols VALUES
                ('impl.py', 1, 'start', 'target', NULL, 'function', 'python');
            INSERT INTO relations VALUES
                ('consumer', 'consumer.py', 2, 9, NULL, 'start', 'ambiguous', NULL, 'invocation');
            """
        )
        for name in ("consumer", "impl"):
            path = tmp_path / f"{name}.py"
            db.execute(
                "INSERT INTO files VALUES (?, ?, 'python', ?)",
                (name, path.name, hashlib.sha256(path.read_bytes()).hexdigest()),
            )
        db.commit()
    report = _compare(index, tmp_path, tmp_path)
    assert report["counts"] == {"baseline_ambiguous": 1, "matched_ambiguous_new": 1}
    (tmp_path / "impl.py").write_text("def start(): return 1", encoding="utf-8")
    with pytest.raises(ValueError, match=r"stale indexed files: impl\.py"):
        _compare(index, tmp_path, tmp_path)
