"""Bounds and negative controls for the frozen declaration experiment."""

import json
from pathlib import Path

import pytest

from research.benchmarks.trial import wire
from research.navigation.declarations78 import project
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, estimate_tokens, inspect_symbols
from synapse.core.workspace import db_file_path


def _inspect(root: Path, source: str, filename: str = "Example.cs") -> str:
    path = root / filename
    path.write_text(source)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_file_path(root), read_only=True)
    with index.read_session() as reads:
        (owner,) = (s for s in reads.list_symbols_for_file(path.name) if s.name == "Sample")
    return inspect_symbols(index, InspectRequest((symbol_handle(owner.id),)), workspace_root=root)


@pytest.mark.parametrize(
    "body",
    [
        "int Limit = 7; return Check(Limit);",
        "return Check(other.Limit);",
        'return Check("Limit");',
        "return Check(42); // Limit",
    ],
)
def test_no_binding_from_shadow_or_text(tmp_path: Path, body: str) -> None:
    raw = _inspect(
        tmp_path, "class Box {\n const int Limit = 3;\n int Sample() {\n" + body + "\n }\n}"
    )
    assert project(tmp_path, raw) == raw


@pytest.mark.parametrize(
    "fields",
    [
        "const int Limit = 1;\nconst int Limit = 2;",
        "const int Limit =\n 1;",
        "const int Limit = " + "1 + " * 40 + "1;",
        "int Limit = 3;",
    ],
)
def test_skip_duplicate_multiline_oversize_and_mutable_fields(tmp_path: Path, fields: str) -> None:
    raw = _inspect(tmp_path, "class Box {\n" + fields + "\n int Sample() => Check(Limit);\n}")
    assert project(tmp_path, raw) == raw


def test_scope_hash_and_budget(tmp_path: Path) -> None:
    raw = _inspect(
        tmp_path,
        "class Other {\n const int Limit = 7;\n}\n"
        "class Box {\n const int Limit = 3;\n int Sample() => Check(Limit);\n}",
    )
    assert project(tmp_path, raw, local=False) == raw
    page = json.loads(project(tmp_path, raw))
    assert page["symbols"][0]["declarations"] == [dict(f=0, l=5, text="const int Limit = 3;")]
    base = json.loads(raw)
    base["budget"]["budget_tokens"] = estimate_tokens(raw)
    assert project(tmp_path, wire(base)) == wire(base)
    (tmp_path / "Example.cs").write_text("changed")
    assert project(tmp_path, raw) == raw


def test_stored_reference_requires_unchanged_target_and_member_site(tmp_path: Path) -> None:
    target = tmp_path / "Settings.cs"
    target.write_text("public class Settings {\n public const int Limit = 7;\n}")
    raw = _inspect(tmp_path, "class Box {\n int Sample() => Settings.Limit;\n}")
    result = json.loads(project(tmp_path, raw, local=False))
    assert result["symbols"][0]["declarations"][0]["text"] == "public const int Limit = 7;"
    data = json.loads(raw)
    group = next(g for g in data["symbols"][0]["refs_out"] if g[1] == "Limit")
    group[4][0][2] = "ambiguous"
    assert project(tmp_path, wire(data), local=False) == wire(data)
    target.write_text("changed")
    assert project(tmp_path, raw) == raw


@pytest.mark.parametrize("expr", ["πlimit", "limit + 1", "other.limit", "limit"])
def test_go_requires_whole_bare_identifier(tmp_path: Path, expr: str) -> None:
    raw = _inspect(
        tmp_path,
        f"package example\nvar limit = 3\nvar πlimit = 4\nfunc Sample() int {{ return {expr} }}",
        "example.go",
    )
    rows = json.loads(project(tmp_path, raw))["symbols"][0].get("declarations", [])
    expected = {"limit": (2, 3), "πlimit": (3, 4)}
    if expr in expected:
        line, value = expected[expr]
        assert rows == [dict(f=0, l=line, text=f"var {expr} = {value}")]
    else:
        assert rows == []
