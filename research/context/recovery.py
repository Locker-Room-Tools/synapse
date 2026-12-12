"""Measure bounded module lookup against top-level Python import statements."""

import argparse
import ast
import json
import sqlite3
from collections import Counter
from collections.abc import Callable
from importlib import import_module
from pathlib import Path

from research.context.replay import Payload, replay
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import hash_source
from synapse.core.workspace import db_path


def recover(connection: sqlite3.Connection, path: str, module: str, source: bytes) -> Payload:
    """Return up to four indexed statements for a known module in one file."""
    rows = connection.execute(
        """
        SELECT s.id, s.handle, s.start_line, s.end_line, s.start_byte, s.end_byte,
               f.content_hash, count(*) OVER ()
        FROM symbols AS s JOIN files AS f ON f.id = s.file_id
        WHERE f.path = ? AND s.name = ? AND s.kind = 'import' AND s.container_id IS NULL
        ORDER BY s.start_byte, s.id LIMIT 4
        """,
        (path, module),
    ).fetchall()
    result: Payload = {"path": path, "module": module, "imports": [], "indexed": 0}
    digest = hash_source(source)
    for key, handle, first, last, start, end, expected, total in rows:
        result["indexed"] = total
        if expected != digest:
            result["rejected"] = "stale"
            break
        if handle != symbol_handle(key) or not 0 <= start < end <= len(source):
            raise ValueError(f"Bad indexed import in {path} at {first}")
        if end - start <= 1024:
            result["imports"].append(
                {"h": handle, "lines": [first, last], "text": source[start:end].decode()}
            )
    result["omitted"] = result["indexed"] - len(result["imports"])
    return result


def survey(root: Path, cost: Callable[[str], int]) -> Payload:
    probes = replay(root, cost, Path(__file__).with_name("probes.csv"))["probes"]
    totals: Counter[str] = Counter()
    statements: dict[tuple[str, str], list[int]] = {}
    with SymbolIndex(db_path(root)).read_session() as reads:
        for file in sorted((root / "src").rglob("*.py")):
            path = file.relative_to(root).as_posix()
            source = file.read_bytes()
            for node in ast.parse(source).body:
                if not isinstance(node, ast.Import | ast.ImportFrom):
                    continue
                module = (
                    (node.module or "") if isinstance(node, ast.ImportFrom) else node.names[0].name
                )
                payload = recover(reads.connection, path, module, source)
                charge = cost(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
                matches = [
                    row["h"]
                    for row in payload["imports"]
                    if row["lines"] == [node.lineno, node.end_lineno]
                    and row["text"] == ast.get_source_segment(source.decode(), node)
                ]
                if matches and len(reads.get_symbols_by_handles(matches)) != 1:
                    raise ValueError("Expected one followable handle")
                groups = ["all"]
                if any(alias.asname for alias in node.names):
                    groups.append("aliases")
                if node.end_lineno != node.lineno:
                    groups.append("multiline")
                if not matches:
                    groups.append(f"missing_{module}")
                for group in groups:
                    totals[group] += 1
                    totals[group + "_found"] += int(len(matches) == 1)
                    totals[group + "_tokens"] += charge
                if len(matches) == 1:
                    statements.setdefault((path, module), []).append(charge)

    paired = {}
    for arm, declarations in probes["groups"]["peer_or_constant"].items():
        calls = declarations["extra_calls"]
        tokens = declarations["total_tokens"]
        for probe in probes["outcomes"]:
            if probe["kind"] != "import":
                continue
            (charge,) = statements[probe["path"], probe["target"]]
            tokens += probe[arm]["inspect_tokens"]
            if not probe[arm]["available"]:
                calls += 1
                tokens += charge
        paired[arm] = {"extra_calls": calls, "tokens": tokens, "unsolved": declarations["unsolved"]}
    return {"import_statements": totals, "probes": paired}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    encoding = import_module("tiktoken").get_encoding("o200k_base")
    print(
        json.dumps(
            survey(
                parser.parse_args().workspace.resolve(),
                lambda raw: len(encoding.encode_ordinary(raw)),
            ),
            indent=2,
        )
    )
