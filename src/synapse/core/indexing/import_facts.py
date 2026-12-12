"""Transactional import dependencies shared by Python and TypeScript writers."""

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(slots=True)
class ImportFacts:
    # Schema 7 retains the historical table name. Only dep:path is shared,
    # keyed by the full workspace-relative path including its extension.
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
