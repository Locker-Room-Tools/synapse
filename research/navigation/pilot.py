"""Compare sequential inspection with a bounded opening around a known use line."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from synapse.core.index import SymbolIndex, hash_source, read_verified_source_window, symbol_handle
from synapse.core.models import Symbol
from synapse.core.navigation import InspectFocus, InspectRequest, inspect_symbols
from tests.core.navigation.builders import add_file, build_index, make_symbol

WIRE_LIMIT = 9_600
RADIUS = 4
MAX_REQUESTS = 100
START, END = 4, 604
USES = {8: "    head_call()", 580: "    distant_call()"}


@dataclass(frozen=True, slots=True)
class Measurement:
    line: str
    requests: int
    response_chars: int


def check_target(symbol: Symbol, target: int) -> None:
    if type(target) is not int or not symbol.start_line <= target <= symbol.end_line:
        raise ValueError(f"line {target!r} is outside the symbol")


def open_direct(workspace: Path, symbol: Symbol, content_hash: str, target: int) -> str:
    check_target(symbol, target)
    start = max(target - RADIUS, symbol.start_line)
    end = min(target + RADIUS, symbol.end_line)
    window = read_verified_source_window(
        workspace, symbol, start_line=start, max_lines=end - start + 1, content_hash=content_hash
    )
    if window.stale:
        raise ValueError("stale source")
    if window.slice is None or window.slice.end_line < target:
        raise ValueError("source unavailable")

    reply = {
        "h": symbol_handle(symbol.id),
        "file": symbol.file_path,
        "lines": [start, window.slice.end_line],
        "omitted_before": start - symbol.start_line,
        "omitted_after": symbol.end_line - window.slice.end_line,
        "text": window.slice.text,
    }
    wire = json.dumps(reply, separators=(",", ":"), ensure_ascii=False)
    if len(wire) > WIRE_LIMIT:
        raise ValueError("source window exceeds the wire limit")
    return wire


def open_sequential(
    index: SymbolIndex,
    workspace: Path,
    symbol: Symbol,
    target: int,
    *,
    focus: InspectFocus = "default",
) -> Measurement:
    check_target(symbol, target)
    handle = symbol_handle(symbol.id)
    token = handle
    next_start = symbol.start_line
    response_chars = 0
    for requests in range(1, MAX_REQUESTS + 1):
        request = InspectRequest(symbols=(token,), focus=focus if requests == 1 else "default")
        wire = inspect_symbols(index, request, workspace_root=workspace)
        response_chars += len(wire)
        payload: dict[str, Any] = json.loads(wire)
        entries = payload.get("symbols" if requests == 1 else "continuations", [])
        if not entries:
            break
        entry = entries[0]
        if entry["h"] != handle or payload["files"][entry["f"]] != symbol.file_path:
            raise ValueError("inspection returned a different symbol")
        source = entry.get("src") if requests == 1 else entry
        if not source or "text" not in source:
            break
        start, end = source["lines"]
        lines = source["text"].split("\n")
        if start != next_start or not start <= end <= symbol.end_line:
            raise ValueError("inspection returned a gap or overlap")
        if len(lines) != end - start + 1:
            raise ValueError("inspection text does not match the returned span")
        if target <= end:
            return Measurement(lines[target - start], requests, response_chars)
        token = source.get("next")
        if not token:
            break
        next_start = end + 1
    raise ValueError(f"target line {target} unavailable after {requests} requests")


def make_fixture(workspace: Path) -> tuple[SymbolIndex, Symbol, str]:
    symbol = make_symbol("py:pilot", "example", "example.py", line=START, end_line=END)
    lines = ["# Before the symbol", "", "", "def example():"]
    lines.extend(USES.get(line, f"    value += {line}") for line in range(START + 1, END))
    lines.extend(("    return value", "# After the symbol"))
    data = ("\n".join(lines) + "\n").encode()
    (workspace / symbol.file_path).write_bytes(data)
    content_hash = hash_source(data)
    index = build_index(workspace)
    add_file(index, symbol.file_path, [symbol], content_hash=content_hash)
    return index, symbol, content_hash


def main() -> None:
    with TemporaryDirectory() as directory:
        workspace = Path(directory)
        index, symbol, content_hash = make_fixture(workspace)
        for target, expected in USES.items():
            sequential = open_sequential(index, workspace, symbol, target)
            wire = open_direct(workspace, symbol, content_hash, target)
            direct = json.loads(wire)
            direct_line = direct["text"].split("\n")[target - direct["lines"][0]]
            if sequential.line != expected or direct_line != expected:
                raise ValueError(f"source mismatch at line {target}")
            print(
                json.dumps(
                    {
                        "target": target,
                        "sequential_inspection": asdict(sequential),
                        "direct_source_only": asdict(Measurement(direct_line, 1, len(wire))),
                    }
                )
            )


if __name__ == "__main__":
    main()
