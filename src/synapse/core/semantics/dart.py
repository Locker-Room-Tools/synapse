"""Saved calls through explicit Dart import prefixes."""

import re
from pathlib import Path
from typing import Self

from tree_sitter import Parser

from synapse.core.languages import get_installed_language
from synapse.core.semantics.evidence import Location
from synapse.core.semantics.lsp import identifier_at
from synapse.core.semantics.modules import RootModules


def _prefixes(raw: bytes) -> set[bytes]:
    root = Parser(get_installed_language("dart")).parse(raw).root_node
    if root.has_error:
        raise ValueError
    names = set[bytes]()
    for child in root.named_children:
        if child.type in {"part_directive", "part_of_directive"}:
            raise ValueError
        if child.type != "import_or_export":
            continue
        match = re.fullmatch(
            rb"""import\s+(['"])(?:[A-Za-z0-9_-]+\.dart|dart:[a-z_]+)\1(?:\s+as\s+(\w+))?\s*;""",
            raw[child.start_byte : child.end_byte],
        )
        if not match:
            raise ValueError
        if prefix := match[2]:
            names.add(prefix)
    return names


class DartPackage(RootModules):
    language = "dart"
    provider = "Dart SDK"
    source_pattern = r"[A-Za-z0-9_-]+\.dart"

    @classmethod
    def capture(cls, root: Path, binary: Path, sources: tuple[str, ...]) -> Self:
        package = super().capture(root, binary, sources)
        for raw in package.files.values():
            _prefixes(raw)
        return package

    def arguments(self, home: Path) -> tuple[str, ...]:
        return ("language-server", "--protocol=lsp")

    def select(self, file: str, line: int, column: int) -> Location | None:
        raw = self.files.get(file)
        if not raw or not (hit := identifier_at(raw, file, line, column, "dart", "identifier")):
            return None
        name, location = hit
        field = name.parent
        if not field or field.type != "unconditional_assignable_selector":
            return None
        selector = field.parent
        if not selector or selector.type != "selector":
            return None
        prefix, call = selector.prev_named_sibling, selector.next_named_sibling
        if (
            not prefix
            or prefix.type != "identifier"
            or raw[prefix.start_byte : prefix.end_byte] not in _prefixes(raw)
            or not call
            or call.type != "selector"
            or not call.named_child(0)
            or call.named_child(0).type != "argument_part"
        ):
            return None
        return location
