"""Approved Dart inputs, call positions and declaration evidence."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.cli.main import main
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_dart_use
from synapse.core.semantics import DartPackage, Location
from synapse.core.workspace import db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Dart SDK")
BINARY = Path(sys.executable).resolve()
FILES = ("main.dart", "rates.dart")
LINE = "int total() { var x = '📦'; return api.price(); }"
COLUMN = LINE.encode().index(b"price") + 1


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "main.dart").write_text(f"import 'rates.dart' as api;\n{LINE}\n", encoding="utf-8")
    (root / "rates.dart").write_text("int price() => price();\n")
    return root


@pytest.mark.parametrize(
    "directive",
    [
        "import '../rates.dart' as api;",
        "import 'package:shop/rates.dart';",
        "import 'file:///tmp/x.dart';",
        "part 'other.dart';",
        "export 'other.dart';",
        "import 'rates.dart' if (dart.library.io) '../unsafe.dart';",
    ],
)
def test_reject_external_inputs(project: Path, directive: str) -> None:
    (project / "main.dart").write_text(directive)
    with pytest.raises(ValueError):
        DartPackage.capture(project, BINARY, FILES)


def test_nested_sources_remain_unsupported(project: Path) -> None:
    (project / "lib").mkdir()
    (project / "rates.dart").rename(project / "lib/rates.dart")
    with pytest.raises(ValueError):
        DartPackage.capture(project, BINARY, ("main.dart", "lib/rates.dart"))


def test_activation(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    args = ["serve", "--workspace", str(project), "--dart", str(BINARY)]
    with patch("synapse.cli.main.run") as run:
        assert main(args) == 2
        args.extend(["--dart-source", "main.dart"])
        assert main([*args, "--lua-source", "x.lua"]) == 2
        run.assert_not_called()
        monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
        assert main(args) == 0
        assert run.call_args.kwargs["dart"] is None


def test_select_call_only(project: Path) -> None:
    (project / "main.dart").write_text(
        "import 'rates.dart' as api;\nvoid f(){\napi.price;\nobj.price();\napi.price();\n}"
    )
    package = DartPackage.capture(project, BINARY, FILES)
    assert package.select("main.dart", 3, 5) is None
    assert package.select("main.dart", 4, 5) is None
    assert package.select("main.dart", 5, 6) is None
    assert package.select("main.dart", 5, 5) is not None


def test_target_and_freshness(project: Path) -> None:
    index_workspace(project)
    package = DartPackage.capture(project, BINARY, FILES)
    with SymbolIndex(db_file_path(project), read_only=True).read_session() as reads:
        (caller,) = reads.list_symbols_for_file("main.dart")

    async def lookup(column: int, *, edit: bool = False) -> str:
        async def answer(root: Path, *args: object, **kwargs: object) -> object:
            assert {p.name for p in root.iterdir()} == set(FILES)
            assert isinstance(args[2], Location) and args[2].original == (
                1,
                LINE.index("price") + 1,
            )
            if edit:
                (project / "rates.dart").write_text("int price() => 5;")
            return [
                {
                    "uri": (root / "rates.dart").as_uri(),
                    "range": {
                        "start": {"line": 0, "character": column},
                        "end": {"line": 0, "character": column + 5},
                    },
                }
            ]

        with patch("synapse.core.semantics.modules.request_definition", answer):
            return await inspect_dart_use(package, symbol_handle(caller.id), 2, COLUMN)

    assert json.loads(asyncio.run(lookup(4)))["definition"]["line"] == 1
    assert json.loads(asyncio.run(lookup(15)))["definition_rejected"] == "invalid"
    stale = json.loads(asyncio.run(lookup(4, edit=True)))
    assert stale["definition_rejected"] == "stale" and "definition" not in stale
