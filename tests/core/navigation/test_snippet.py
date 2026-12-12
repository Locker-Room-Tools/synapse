"""Verify bounded AST snippets against the indexed file snapshot."""

import json
import os
from pathlib import Path

import pytest
from tree_sitter import Language

from synapse.core.index import SymbolIndex, hash_source, symbol_handle
from synapse.core.languages import GrammarNotInstalledError
from synapse.core.navigation import InspectRequest, inspect_symbols, snippet
from synapse.core.navigation.budget import CHARS_PER_TOKEN, INSPECT_MIN_TOKEN_BUDGET
from tests.core.navigation.builders import add_file, build_index, make_symbol

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Snippet source reads require POSIX")

FILE = "caller.py"
KEY = "py:caller"
HANDLE = symbol_handle(KEY)


def _index_source(workspace: Path, source: bytes, *, file: str = FILE) -> SymbolIndex:
    path = workspace / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(source)
    last_line = len(source.splitlines())
    symbol = make_symbol(KEY, "caller", file, line=1, end_line=last_line)
    index = build_index(workspace)
    add_file(index, file, [symbol], content_hash=hash_source(source))
    return index


def _inspect(
    workspace: Path,
    index: SymbolIndex,
    line: int,
    *,
    key: str = KEY,
    token_budget: int = 2400,
    column: int | None = None,
) -> str:
    request = InspectRequest(
        (key,), mode="snippet", line=line, token_budget=token_budget, column=column
    )
    return inspect_symbols(index, request, workspace_root=workspace)


@pytest.mark.parametrize(
    ("source", "line", "call", "call_lines", "header", "header_lines", "omitted"),
    [
        (
            "def caller(x):\n    if x > 0:\n        return send(x)\n",
            3,
            "send(x)",
            [3, 3],
            "if x > 0:",
            [2, 2],
            1,
        ),
        (
            "def caller(x):\n    if x:\n        if x.ok:\n            pass\n"
            "        else:\n            send(x)\n",
            6,
            "send(x)",
            [6, 6],
            "else:",
            [5, 5],
            4,
        ),
        (
            "def caller(x):\n    if not x:\n        pass\n    elif x.ok:\n        send(x)\n",
            5,
            "send(x)",
            [5, 5],
            "elif x.ok:",
            [4, 4],
            3,
        ),
        (
            "def caller(x):\n    if x:\n        if x.ok: send(x)\n",
            3,
            "send(x)",
            [3, 3],
            "if x.ok:",
            [3, 3],
            2,
        ),
        (
            "def caller(x):\n    if (\n        ready\n    ):\n        send(x)\n",
            5,
            "send(x)",
            [5, 5],
            "if (\n        ready\n    ):",
            [2, 4],
            1,
        ),
        (
            "def caller(x):\n    if ready(x):\n        pass\n",
            2,
            "ready(x)",
            [2, 2],
            None,
            None,
            2,
        ),
        (
            "def caller(x):\n    if x:\n        def nested():\n            send(x)\n",
            4,
            "send(x)",
            [4, 4],
            None,
            None,
            3,
        ),
        (
            "def caller(xs):\n    for x in xs:\n        pass\n    else:\n        send(xs)\n",
            5,
            "send(xs)",
            [5, 5],
            None,
            None,
            4,
        ),
        (
            "def caller(é):\n    结果 = 客户.发送(é)\n",
            2,
            "客户.发送(é)",
            [2, 2],
            None,
            None,
            1,
        ),
        (
            "def caller(x):\r\n    (x\r\n        .send(\r\n           123))\r\n",
            3,
            "x\r\n        .send(\r\n           123)",
            [2, 4],
            None,
            None,
            1,
        ),
        (
            "def caller():\n    send(\n" + "        1,\n" * 9 + "    )\n",
            2,
            "send(\n" + "        1,\n" * 9 + "    )",
            [2, 12],
            None,
            None,
            1,
        ),
        (
            "def caller():\n    item = x\n    send(item)\n",
            3,
            "send(item)",
            [3, 3],
            None,
            None,
            2,
        ),
    ],
    ids=[
        "if",
        "nested-else",
        "elif",
        "single-line-suite",
        "multiline-header",
        "condition",
        "nested-function",
        "for-else",
        "unicode",
        "multiline-attribute-crlf",
        "long-arguments",
        "separate-assignment",
    ],
)
def test_snippet_returns_only_full_syntactic_spans(
    tmp_path: Path,
    source: str,
    line: int,
    call: str,
    call_lines: list[int],
    header: str | None,
    header_lines: list[int] | None,
    omitted: int,
) -> None:
    index = _index_source(tmp_path, source.encode())
    wire = _inspect(tmp_path, index, line, key=HANDLE)
    assert wire == _inspect(tmp_path, index, line)
    result = json.loads(wire)
    expected: dict[str, object] = {
        "h": HANDLE,
        "file": FILE,
        "line": line,
        "symbol_lines": [1, len(source.splitlines())],
        "call": {"text": call, "lines": call_lines},
        "omitted_lines": omitted,
    }
    if header is not None:
        expected["header"] = {"text": header, "lines": header_lines}
    assert result["snippet"] == expected
    assert result["coverage"] == {
        "scope": "selected-symbol-call-snippet",
        "snippet_returned": True,
        "header_omitted": False,
        "exhaustive": False,
    }
    assert result["payload_complete"] is True


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b"send(a); send(b)", "ambiguous-call"),
        (b"send(read())", "ambiguous-call"),
        (b"send(); registry[k]()", "ambiguous-call"),
        (b"factory()()", "ambiguous-call"),
        (b"value = 'send(a)'", "no-call"),
        (b"(send)(a)", "no-call"),
        (b"send(a)\n    pass $$$", "malformed-source"),
        (b"send(a)\n    # \x8e", "malformed-source"),
        (b"send(a)\n#" + b"a" * 131_072, "source-too-large"),
        (b"send('" + b"a" * 12_000 + b"')", "source-over-budget"),
    ],
)
def test_rejections_include_coverage(tmp_path: Path, body: bytes, reason: str) -> None:
    index = _index_source(tmp_path, b"def caller():\n    " + body + b"\n")
    wire = _inspect(tmp_path, index, 2)
    result = json.loads(wire)
    assert result["snippet_rejected"] == reason
    assert "snippet" not in result
    assert result["coverage"]["snippet_returned"] is False
    assert result["payload_complete"] is (reason != "source-over-budget")
    assert len(wire) <= 2400 * CHARS_PER_TOKEN


def test_column_selects_identifier_in_original_utf8_bytes(tmp_path: Path) -> None:
    source = "def caller():\r\n\tπ = client.send(read('é'), fetch())\r\n"
    index = _index_source(tmp_path, source.encode())
    row = source.splitlines()[1].encode()
    columns = [row.index(name) + 1 for name in (b"send", b"read", b"fetch")]
    ambiguous = json.loads(_inspect(tmp_path, index, 2))
    assert ambiguous["snippet_rejected"] == "ambiguous-call"
    assert ambiguous["columns"] == columns
    assert ambiguous["columns_omitted"] == 0
    expected = ["client.send(read('é'), fetch())", "read('é')", "fetch()"]
    for column, text in zip(columns, expected, strict=True):
        response = json.loads(_inspect(tmp_path, index, 2, column=column, key=HANDLE))
        assert response["snippet"]["column"] == column
        assert response["snippet"]["call"]["text"] == text
    for invalid in (columns[0] - 1, row.index(b"client") + 1, len(row) + 1):
        result = json.loads(_inspect(tmp_path, index, 2, column=invalid))
        assert result["snippet_rejected"] == "no-call"
        assert "snippet" not in result


def test_ambiguous_columns_are_bounded_and_exclude_dynamic_targets(tmp_path: Path) -> None:
    source = b"def caller():\n    " + b"f(); " * 10 + b"registry[k]()\n"
    index = _index_source(tmp_path, source)
    wire = _inspect(tmp_path, index, 2, token_budget=INSPECT_MIN_TOKEN_BUDGET)
    assert len(wire) <= CHARS_PER_TOKEN * INSPECT_MIN_TOKEN_BUDGET
    result = json.loads(wire)
    assert result["columns"] == list(range(5, 45, 5))
    assert result["columns_omitted"] == 2
    assert json.loads(_inspect(tmp_path, index, 2, column=50))["snippet"]["column"] == 50
    assert json.loads(_inspect(tmp_path, index, 2, column=55))["snippet_rejected"] == "no-call"


def test_column_selects_only_direct_call_in_factory_chain(tmp_path: Path) -> None:
    index = _index_source(tmp_path, b"def caller():\n    factory()()\n")
    assert json.loads(_inspect(tmp_path, index, 2))["columns"] == [5]
    result = json.loads(_inspect(tmp_path, index, 2, column=5))
    assert result["snippet"]["call"]["text"] == "factory()"


@pytest.mark.parametrize("column", [0, -1, True])
def test_column_requires_positive_integer(column: int) -> None:
    with pytest.raises(ValueError, match="column"):
        InspectRequest((KEY,), line=2, mode="snippet", column=column)


def test_column_requires_snippet_and_line() -> None:
    with pytest.raises(ValueError, match="column"):
        InspectRequest((KEY,), line=2, column=5)
    with pytest.raises(ValueError, match="column"):
        InspectRequest((KEY, HANDLE), mode="path", column=5)
    with pytest.raises(ValueError, match="line"):
        InspectRequest((KEY,), mode="snippet", column=5)


def test_changed_source_is_rejected_before_parse(tmp_path: Path) -> None:
    index = _index_source(tmp_path, b"def caller():\n    send(a)\n")
    (tmp_path / FILE).write_bytes(b"def caller():\n    send(b)\n")
    assert json.loads(_inspect(tmp_path, index, 2))["snippet_rejected"] == "stale"
    assert json.loads(_inspect(tmp_path, index, 2, column=5))["snippet_rejected"] == "stale"
    assert json.loads(_inspect(tmp_path, index, 3))["snippet_rejected"] == "out-of-range"
    assert (
        json.loads(_inspect(tmp_path, index, 2, key="py:unknown"))["snippet_rejected"]
        == "unknown-symbol"
    )


def test_missing_cached_grammar_is_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(name: str) -> Language:
        raise GrammarNotInstalledError(name)

    index = _index_source(tmp_path, b"def caller():\n    send(a)\n")
    monkeypatch.setattr(snippet, "get_installed_language", unavailable)
    assert json.loads(_inspect(tmp_path, index, 2))["snippet_rejected"] == "grammar-unavailable"


def test_parent_symlink_is_rejected_even_for_matching_indexed_bytes(tmp_path: Path) -> None:
    file = "inside/caller.py"
    index = _index_source(tmp_path, b"def caller():\n    send(a)\n", file=file)
    (tmp_path / "inside").rename(tmp_path / "moved")
    (tmp_path / "inside").symlink_to(tmp_path / "moved", target_is_directory=True)
    assert json.loads(_inspect(tmp_path, index, 2))["snippet_rejected"] == "source-unavailable"


def test_header_is_omitted_whole_before_the_call(tmp_path: Path) -> None:
    content = b"def caller():\n    if " + b"a" * 2_500 + b":\n        send(a)\n"
    index = _index_source(tmp_path, content)
    budget = INSPECT_MIN_TOKEN_BUDGET
    wire = _inspect(tmp_path, index, 3, token_budget=budget)
    assert len(wire) <= budget * CHARS_PER_TOKEN
    result = json.loads(wire)
    assert result["snippet"]["call"] == {"text": "send(a)", "lines": [3, 3]}
    assert "header" not in result["snippet"]
    assert result["snippet"]["omitted_lines"] == 2
    assert result["coverage"]["header_omitted"] is True
    assert result["payload_complete"] is False
