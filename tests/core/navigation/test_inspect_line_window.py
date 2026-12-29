"""Known-line inspection returns only verified whole source lines."""

import json
from pathlib import Path
from typing import cast

import pytest

from synapse.core.index import SymbolIndex, hash_source, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.navigation.budget import CHARS_PER_TOKEN, INSPECT_MIN_TOKEN_BUDGET
from synapse.core.workspace import db_path
from tests.core.navigation.builders import add_file, build_index, make_symbol

FILE = "caller.py"
KEY = "py:caller"
HANDLE = symbol_handle(KEY)
FIRST, LAST = 4, 604
TARGET = 580
USE = "    distant_call()"


def _indexed_source(workspace: Path, *, wide_line: int | None = None) -> SymbolIndex:
    lines = [f"    value += {line}" for line in range(1, LAST + 2)]
    lines[FIRST - 1] = "def caller():"
    lines[TARGET - 1] = USE
    if wide_line is not None:
        lines[wide_line - 1] = '"' * 1100
    data = ("\n".join(lines) + "\n").encode()
    (workspace / FILE).write_bytes(data)
    index = build_index(workspace)
    symbol = make_symbol(KEY, "caller", FILE, line=FIRST, end_line=LAST)
    add_file(index, FILE, [symbol], content_hash=hash_source(data))
    return index


@pytest.mark.parametrize(
    ("key", "target", "span"),
    [(KEY, FIRST, [4, 8]), (HANDLE, TARGET, [576, 584]), (KEY, LAST, [600, 604])],
)
def test_line_window_has_exact_span_and_omissions(
    tmp_path: Path, key: str, target: int, span: list[int]
) -> None:
    index = _indexed_source(tmp_path)
    result = json.loads(
        inspect_symbols(index, InspectRequest((key,), line=target), workspace_root=tmp_path)
    )
    assert set(result) == {"window", "coverage", "payload_complete", "budget"}
    assert result["coverage"] == {
        "scope": "selected-symbol-source-window",
        "window_returned": True,
    }
    assert result["payload_complete"]
    first, last = span
    lines = (tmp_path / FILE).read_text(encoding="utf-8").splitlines()
    assert result["window"] == {
        "h": HANDLE,
        "file": FILE,
        "symbol_lines": [FIRST, LAST],
        "line": target,
        "lines": span,
        "omitted_before": first - FIRST,
        "omitted_after": LAST - last,
        "text": "\n".join(lines[first - 1 : last]),
    }
    if target == TARGET:
        assert result["window"]["text"].split("\n")[target - first] == USE


@pytest.mark.parametrize("line", [False, True, 580.0, "580", 0, -1])
def test_line_requires_positive_non_boolean_integer(line: object) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        InspectRequest((KEY,), line=cast(int, line))


@pytest.mark.parametrize("keys", [(), (KEY, KEY), ("c_abc@40:abc",)])
def test_line_requires_one_symbol_and_no_continuation(keys: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="exactly one symbol"):
        InspectRequest(keys, line=TARGET)


@pytest.mark.parametrize(
    ("key", "line", "reason"),
    [
        ("py:missing", TARGET, "unknown-symbol"),
        (KEY, FIRST - 1, "out-of-range"),
        (KEY, LAST + 1, "out-of-range"),
        (KEY, TARGET, "stale"),
        (KEY, TARGET, "source-unavailable"),
    ],
)
def test_line_rejections_have_explicit_coverage(
    tmp_path: Path, key: str, line: int, reason: str
) -> None:
    index = _indexed_source(tmp_path)
    if reason == "stale":
        (tmp_path / FILE).write_text("new bytes", encoding="utf-8")
    elif reason == "source-unavailable":
        (tmp_path / FILE).unlink()
    result = json.loads(
        inspect_symbols(index, InspectRequest((key,), line=line), workspace_root=tmp_path)
    )
    assert result["window_rejected"] == reason
    assert result["coverage"]["window_returned"] is False
    assert "window" not in result


@pytest.mark.parametrize("wide_line", [TARGET - 1, TARGET])
def test_escaped_source_respects_minimum_wire_budget(tmp_path: Path, wide_line: int) -> None:
    index = _indexed_source(tmp_path, wide_line=wide_line)
    request = InspectRequest((KEY,), line=TARGET, token_budget=INSPECT_MIN_TOKEN_BUDGET)
    wire = inspect_symbols(index, request, workspace_root=tmp_path)
    assert len(wire) <= INSPECT_MIN_TOKEN_BUDGET * CHARS_PER_TOKEN
    result = json.loads(wire)
    assert result["payload_complete"] is False
    if wide_line == TARGET:
        assert result["window_rejected"] == "source-over-budget"
        assert result["coverage"]["window_returned"] is False
        assert "window" not in result
    else:
        assert result["window"]["lines"] == [TARGET, TARGET]
        assert result["window"]["text"] == USE
        assert result["window"]["omitted_before"] == TARGET - FIRST
        assert result["window"]["omitted_after"] == LAST - TARGET


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_all_windows_preserve_parser_rows_and_blank_boundaries(
    tmp_path: Path, newline: str
) -> None:
    lines = [
        'header = "a\u2028b"',
        "def caller():",
        '    value = "x\u0085y"',
        *(["    pass"] * 37),
        "",
        "    target()",
    ]
    data = (newline.join(lines) + newline).encode()
    (tmp_path / FILE).write_bytes(data)
    index = build_index(tmp_path)
    symbol = make_symbol(KEY, "caller", FILE, line=2, end_line=len(lines))
    add_file(index, FILE, [symbol], content_hash=hash_source(data))

    def inspect(key: str, line: int | None = None) -> str:
        request = InspectRequest(symbols=(key,), line=line)
        return inspect_symbols(index, request, workspace_root=tmp_path)

    assert json.loads(inspect(HANDLE))["symbols"][0]["src"]["text"].split("\n") == lines[1:]
    fixed = InspectRequest((HANDLE,), focus="structure")
    head = json.loads(inspect_symbols(index, fixed, workspace_root=tmp_path))["symbols"][0]["src"]
    assert head["text"].split("\n") == lines[1:41]
    page = json.loads(inspect(head["next"]))["continuations"][0]
    assert page["lines"] == [42, 42]
    assert page["text"] == lines[-1]
    direct = json.loads(inspect(HANDLE, 42))["window"]
    assert direct["lines"] == [38, 42]
    assert direct["text"] == "\n".join(lines[37:])


def test_window_locates_only_calls_in_the_selected_owner_and_line(tmp_path: Path) -> None:
    source = tmp_path / "App.cs"
    line = '  return /* café */ pick(7) + pick("x") + other.Value;'
    source.write_text("class App { int quote() { prepare();\n" + line + "\n} }", encoding="utf-8")
    assert not index_workspace(tmp_path).failed_files
    index = SymbolIndex(db_path(tmp_path), read_only=True)
    with index.read_session() as reads:
        owner, caller = reads.list_symbols_for_file("App.cs")
    request = InspectRequest((symbol_handle(caller.id),), line=2)
    window = json.loads(inspect_symbols(index, request, workspace_root=tmp_path))["window"]
    assert window["calls"] == [
        {"name": "pick", "column": line.encode().index(b"pick") + 1},
        {"name": "pick", "column": line.encode().rindex(b"pick") + 1},
    ]
    parent = InspectRequest((owner.id,), line=2)
    assert (
        "calls" not in json.loads(inspect_symbols(index, parent, workspace_root=tmp_path))["window"]
    )
    source.write_text("// saved edit", encoding="utf-8")
    stale = json.loads(inspect_symbols(index, request, workspace_root=tmp_path))
    assert stale["window_rejected"] == "stale" and "window" not in stale


def test_call_hints_are_bounded_and_never_displace_source(tmp_path: Path) -> None:
    name = "f" * 100
    line = "  " + " ".join([f"{name}();"] * 9)
    (tmp_path / "App.cs").write_text(
        "class App { void run() {\n" + line + "\n} }", encoding="utf-8"
    )
    assert not index_workspace(tmp_path).failed_files
    index = SymbolIndex(db_path(tmp_path), read_only=True)
    with index.read_session() as reads:
        (caller,) = reads.get_definition("run")
    request = InspectRequest((caller.id,), line=2)
    window = json.loads(inspect_symbols(index, request, workspace_root=tmp_path))["window"]
    assert len(window["calls"]) == 8 and window["calls_truncated"]
    small = InspectRequest((caller.id,), line=2, token_budget=INSPECT_MIN_TOKEN_BUDGET)
    wire = inspect_symbols(index, small, workspace_root=tmp_path)
    assert len(wire) <= INSPECT_MIN_TOKEN_BUDGET * CHARS_PER_TOKEN
    limited = json.loads(wire)["window"]
    assert limited["text"] == window["text"] and "calls" not in limited
    assert limited["calls_truncated"]
