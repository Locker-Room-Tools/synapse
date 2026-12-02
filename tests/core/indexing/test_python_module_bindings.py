from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.indexing.parser import parse_file
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path


def test_python_module_bindings_in_nested_control_suites(tmp_path: Path) -> None:
    path = tmp_path / "sample.py"
    path.write_text(
        "DIRECT = 0\n"
        "if condition:\n"
        "    for item in items:\n"
        "        if item:\n"
        "            DEEP = 1\n"
        "            lower_name = 1\n"
        "    else:\n"
        "        FOR_ELSE = 2\n"
        "elif alternative:\n"
        "    ELIF = 3\n"
        "else:\n"
        "    ELSE = 4\n"
        "while condition:\n"
        "    WITHIN_WHILE = 5\n"
        "else:\n"
        "    WHILE_ELSE = 6\n"
        "try:\n"
        "    with context():\n"
        "        WITHIN_WITH = 7\n"
        "except Exception:\n"
        "    EXCEPT = 8\n"
        "else:\n"
        "    TRY_ELSE = 9\n"
        "finally:\n"
        "    FINALLY = 10\n"
        "match value:\n"
        "    case 1:\n"
        "        CASE = 11\n"
        "if condition:\n"
        "    def nested_function():\n"
        "        if condition:\n"
        "            FUNCTION_LOCAL = 12\n"
        "    class NestedClass:\n"
        "        if condition:\n"
        "            CLASS_LOCAL = 13\n"
        "        def method(self):\n"
        "            METHOD_LOCAL = 14\n",
        encoding="utf-8",
    )

    symbols = parse_file(path, "python", workspace_root=tmp_path)
    module_names = {symbol.name for symbol in symbols if symbol.container_id is None}
    assert {
        "DIRECT",
        "DEEP",
        "lower_name",
        "FOR_ELSE",
        "ELIF",
        "ELSE",
        "WITHIN_WHILE",
        "WHILE_ELSE",
        "WITHIN_WITH",
        "EXCEPT",
        "TRY_ELSE",
        "FINALLY",
        "CASE",
    } <= module_names
    assert not {"FUNCTION_LOCAL", "CLASS_LOCAL", "METHOD_LOCAL"} & module_names


def test_nested_binding_handles_resolve_to_distinct_sources(tmp_path: Path) -> None:
    path = tmp_path / "sample.py"
    path.write_text(
        "if condition:\n"
        "    if other:\n"
        "        BOM_UTF32 = first_value\n"
        "else:\n"
        "    BOM_UTF32 = second_value\n",
        encoding="utf-8",
    )
    index_workspace(tmp_path)
    index = SymbolIndex(db_path(tmp_path))
    oriented: dict[str, Any] = json.loads(
        orient_workspace(index, OrientRequest(terms=("BOM_UTF32",)), workspace_root=tmp_path)
    )
    matches = [match for match in oriented["matches"] if match["n"] == "BOM_UTF32"]
    handles = [match["h"] for match in matches]
    assert len(handles) == len(set(handles)) == 2

    inspected: dict[str, Any] = json.loads(
        inspect_symbols(index, InspectRequest(symbols=tuple(handles)), workspace_root=tmp_path)
    )
    assert not inspected.get("missing")
    assert {symbol["h"] for symbol in inspected["symbols"]} == set(handles)
    assert {symbol["src"]["text"].strip() for symbol in inspected["symbols"]} == {
        "BOM_UTF32 = first_value",
        "BOM_UTF32 = second_value",
    }


def test_same_line_bindings_have_distinct_resolvable_handles(tmp_path: Path) -> None:
    (tmp_path / "sample.py").write_text(
        "if condition: REPEATED = 1; REPEATED = 2\n", encoding="utf-8"
    )
    index_workspace(tmp_path)
    index = SymbolIndex(db_path(tmp_path))
    oriented: dict[str, Any] = json.loads(
        orient_workspace(index, OrientRequest(terms=("REPEATED",)), workspace_root=tmp_path)
    )
    handles = [match["h"] for match in oriented["matches"] if match["n"] == "REPEATED"]
    assert len(handles) == len(set(handles)) == 2

    inspected: dict[str, Any] = json.loads(
        inspect_symbols(index, InspectRequest(symbols=tuple(handles)), workspace_root=tmp_path)
    )
    assert not inspected.get("missing")
    assert {symbol["h"] for symbol in inspected["symbols"]} == set(handles)
    assert all(
        "REPEATED = 1; REPEATED = 2" in symbol["src"]["text"] for symbol in inspected["symbols"]
    )


def test_conditional_functions_resolve_to_their_own_branch(tmp_path: Path) -> None:
    (tmp_path / "backend.py").write_text(
        "if available:\n"
        "    try:\n"
        "        @decorate\n"
        "        async def open_backend():\n"
        "            return native_backend\n"
        "    except ImportError:\n"
        "        pass\n"
        "else:\n"
        "    def open_backend():\n"
        "        return fallback_backend\n"
        "def wrapper():\n"
        "    if available:\n"
        "        def open_backend():\n"
        "            return private_backend\n",
        encoding="utf-8",
    )
    index_workspace(tmp_path)
    index = SymbolIndex(db_path(tmp_path))
    oriented = json.loads(
        orient_workspace(index, OrientRequest(terms=("open_backend",)), workspace_root=tmp_path)
    )
    matches = [match for match in oriented["matches"] if match["n"] == "open_backend"]
    assert sorted((match["k"], match["l"]) for match in matches) == [
        ("function", 4),
        ("function", 9),
    ]
    handles = {match["h"]: match["l"] for match in matches}
    assert len(handles) == 2

    inspected = json.loads(
        inspect_symbols(index, InspectRequest(symbols=tuple(handles)), workspace_root=tmp_path)
    )
    assert {
        handles[symbol["h"]]: symbol["src"]["text"].splitlines()[-1].strip()
        for symbol in inspected["symbols"]
    } == {4: "return native_backend", 9: "return fallback_backend"}


def test_conditional_methods_resolve_to_their_class_and_branch(tmp_path: Path) -> None:
    (tmp_path / "factory.py").write_text(
        "def make_client():\n"
        "    class Client:\n"
        "        if available:\n"
        "            @classmethod\n"
        "            async def connect(cls):\n"
        "                return native_client\n"
        "        else:\n"
        "            def connect(self):\n"
        "                def connect():\n"
        "                    return private_client\n"
        "                return fallback_client\n"
        "    return Client\n",
        encoding="utf-8",
    )
    index_workspace(tmp_path)
    index = SymbolIndex(db_path(tmp_path))
    oriented = json.loads(
        orient_workspace(index, OrientRequest(terms=("connect",)), workspace_root=tmp_path)
    )
    matches = [match for match in oriented["matches"] if match["n"] == "connect"]
    assert sorted((match["k"], match["l"]) for match in matches) == [("method", 5), ("method", 8)]
    handles = {match["h"]: match["l"] for match in matches}
    assert len(handles) == 2

    inspected = json.loads(
        inspect_symbols(index, InspectRequest(symbols=tuple(handles)), workspace_root=tmp_path)
    )
    assert {
        handles[symbol["h"]]: (
            symbol["parent"]["n"],
            symbol["src"]["text"].splitlines()[-1].strip(),
        )
        for symbol in inspected["symbols"]
    } == {5: ("Client", "return native_client"), 8: ("Client", "return fallback_client")}


def test_conditional_class_fields_resolve_to_their_own_branch(tmp_path: Path) -> None:
    (tmp_path / "factory.py").write_text(
        "def factory():\n"
        "    class Client:\n"
        "        if available:\n"
        "            if ready:\n"
        "                backend = native\n"
        "        else:\n"
        "            backend = fallback\n"
        "        def connect(self):\n"
        "            if enabled:\n"
        "                backend = private\n",
        encoding="utf-8",
    )
    index_workspace(tmp_path)
    index = SymbolIndex(db_path(tmp_path))
    result = json.loads(
        orient_workspace(index, OrientRequest(terms=("backend",)), workspace_root=tmp_path)
    )
    matches = [match for match in result["matches"] if match["n"] == "backend"]
    assert sorted((match["k"], match["l"]) for match in matches) == [("field", 5), ("field", 7)]
    by_handle = {match["h"]: match["l"] for match in matches}
    inspected = json.loads(
        inspect_symbols(index, InspectRequest(symbols=tuple(by_handle)), workspace_root=tmp_path)
    )
    assert {
        by_handle[symbol["h"]]: (symbol["parent"]["n"], symbol["src"]["text"].strip())
        for symbol in inspected["symbols"]
    } == {5: ("Client", "backend = native"), 7: ("Client", "backend = fallback")}
