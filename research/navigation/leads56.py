"""Offline prototype for a single name-only lead on a failed path request."""

import sqlite3
from collections import Counter, defaultdict
from itertools import islice
from typing import Any

from synapse.core.languages import is_call_usage

MAX_ROWS = 128
MAX_BRANCHES = 6

type Sites = dict[str, dict[str, set[int]]]


class Evidence:
    """Preload a frozen index for the experiment. No compiler data enters selection."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self.nodes = {r["id"]: r for r in db.execute("SELECT * FROM symbols")}
        self.names = Counter(row["name"] for row in self.nodes.values())
        self.in_file = Counter((row["file_path"], row["name"]) for row in self.nodes.values())
        self.witness: dict[tuple[str, str], sqlite3.Row] = {}
        self.calls: Sites = defaultdict(dict)
        self.callers: Sites = defaultdict(dict)
        self.weak: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for row in db.execute(
            """SELECT from_symbol_id, to_symbol_id, from_file_path, start_line, start_byte_col,
                      to_name, usage_kind, resolution, confidence
               FROM relations WHERE kind='references' AND start_line IS NOT NULL
               ORDER BY start_line, start_byte_col, id"""
        ):
            src, dst, line = row["from_symbol_id"], row["to_symbol_id"], row["start_line"]
            caller = self.nodes.get(src)
            if (
                caller is None
                or caller["file_path"] != row["from_file_path"]
                or not caller["start_line"] <= line <= caller["end_line"]
                or (
                    row["usage_kind"] is not None
                    and not is_call_usage(caller["language"], row["usage_kind"])
                )
            ):
                continue
            if row["resolution"] in ("exact", "scoped"):
                if dst in self.nodes and row["usage_kind"] is not None:
                    self.witness.setdefault((src, dst), row)
                    self.calls[src].setdefault(dst, set()).add(line)
                    self.callers[dst].setdefault(src, set()).add(line)
            elif row["to_name"] and len(self.weak[src]) < MAX_ROWS:
                self.weak[src].append(row)

    def lead(self, start: str, end: str) -> dict[str, Any] | None:
        """At most one indexed call on each side of a speculative name match."""
        left = self.calls.get(start, {})
        right = self.callers.get(end, {})
        for src in [start, *islice(left, MAX_BRANCHES)]:
            if src == end:
                continue
            for dst in [end, *islice(right, MAX_BRANCHES)]:
                if src == dst or dst == start or (src == start and dst == end):
                    continue
                for site in self.weak.get(src, ()):
                    if site["to_name"] != self.nodes[dst]["name"]:
                        continue
                    if site["to_symbol_id"] not in (None, dst):
                        continue
                    return {
                        "status": "not-found",
                        "basis": "name-only" if site["usage_kind"] else "neutral-reference",
                        "same_name": self.names[site["to_name"]],
                        "exhaustive": False,
                        "caller": self._label(src),
                        "candidate": self._label(dst),
                        "site": [site["start_line"], site["start_byte_col"]],
                        "resolution": site["resolution"],
                        "confidence": site["confidence"],
                        "use": site["usage_kind"],
                        "from_start": self._hop(start, src) if src != start else None,
                        "to_end": self._hop(dst, end) if dst != end else None,
                    }
        return None

    def _hop(self, src: str, dst: str) -> dict[str, Any]:
        row = self.witness[src, dst]
        return dict(
            line=row["start_line"],
            use=row["usage_kind"],
            res=row["resolution"],
            conf=row["confidence"],
        )

    def _label(self, key: str) -> dict[str, Any]:
        row = self.nodes[key]
        return dict(
            h=row["handle"], name=row["name"], file=row["file_path"], line=row["start_line"]
        )
