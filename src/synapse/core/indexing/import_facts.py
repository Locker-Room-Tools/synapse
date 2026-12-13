"""Transactional import and resolution dependencies shared by incremental writers."""

import hashlib
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import batched


def _lookup_key(name: str) -> str:
    # A failed receiver lookup may contain an entire expression. Bound its
    # storage. A digest collision only widens the set of rechecked files.
    if len(name) <= 128 and name.isidentifier():
        return name
    return "#" + hashlib.blake2b(name.encode(), digest_size=16).hexdigest()


@dataclass(slots=True)
class ImportFacts:
    # Schema 7 retains the historical table name for all dependency facts.
    connection: sqlite3.Connection

    def values(self, path: str, kind: str) -> set[str]:
        return {
            str(row[0])
            for row in self.connection.execute(
                "SELECT value FROM python_import_facts WHERE file_id = ? AND kind = ?", (path, kind)
            )
        }

    def store(
        self, path: str, kind: str, values: set[str], *, touched: set[str] | None = None
    ) -> None:
        if touched is not None and path not in touched:
            if self.values(path, kind) == values:
                return
            touched.add(path)
        self.connection.execute(
            "DELETE FROM python_import_facts WHERE file_id = ? AND kind = ?", (path, kind)
        )
        if not values:
            return
        self.connection.executemany(
            "INSERT INTO python_import_facts (file_id, kind, value) VALUES (?, ?, ?)",
            ((path, kind, value) for value in sorted(values)),
        )

    def dependent_paths(self, changed: Iterable[tuple[str, str]]) -> set[str]:
        paths: set[str] = set()
        for kind, value in sorted(changed):
            paths.update(
                str(row[0])
                for row in self.connection.execute(
                    "SELECT file_id FROM python_import_facts WHERE kind = ? AND value = ? "
                    "AND kind IN ('dep:path', 'dep:mutated', 'mutation')",
                    (f"dep:{kind}", value),
                )
            )
        return paths

    def store_resolution_inputs(
        self, path: str, names: set[str], *, touched: set[str] | None
    ) -> None:
        self.store(path, "dep:resolution", {_lookup_key(n) for n in names}, touched=touched)

    def resolution_dependents(self, names: set[str]) -> set[str]:
        """Find callers that consulted changed names outside direct reference sites."""
        paths: set[str] = set()
        for batch in batched(sorted(_lookup_key(name) for name in names), 500):
            placeholders = ", ".join("?" for _ in batch)
            rows = self.connection.execute(
                f"SELECT file_id FROM python_import_facts "
                f"WHERE kind = 'dep:resolution' AND value IN ({placeholders})",
                batch,
            )
            paths.update(row[0] for row in rows)
        return paths
