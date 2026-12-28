"""Shared payload plumbing for the two navigation response shapes."""

from collections.abc import Sequence

from synapse.core.index import HANDLE_LENGTH, HANDLE_PREFIX, is_symbol_handle, symbol_handle
from synapse.core.models import Symbol
from synapse.core.navigation.budget import INSPECT_DEFAULT_TOKEN_BUDGET, enforce_budget


def handle_hint(missing: Sequence[str]) -> dict[str, str]:
    for key in missing:
        if key.startswith(HANDLE_PREFIX) and not is_symbol_handle(key):
            return {
                "handle_hint": f"Malformed handle. Copy the {HANDLE_LENGTH}-character h "
                "from the prior result. Retry only the missing symbol."
            }
    return {}


def render_definition(item: dict[str, object], scope: str) -> str:
    def assemble(meta: dict[str, object]) -> dict[str, object]:
        return {
            **({"definition_rejected": item["gap"]} if "gap" in item else {"definition": item}),
            "coverage": {"scope": scope, "exhaustive": False},
            "payload_complete": bool(meta["complete"]),
            "budget": meta,
        }

    return enforce_budget(assemble, (), assemble, token_budget=INSPECT_DEFAULT_TOKEN_BUDGET)


class FileTable:
    """Deduplicated file-path table; payload entries carry indexes into it.

    Built fresh on every assembly pass so dropped entries release their rows.
    """

    def __init__(self) -> None:
        self._indexes: dict[str, int] = {}

    def index(self, path: str) -> int:
        """Return the stable index for a path, adding it on first use."""
        existing = self._indexes.get(path)
        if existing is not None:
            return existing
        assigned = len(self._indexes)
        self._indexes[path] = assigned
        return assigned

    def paths(self) -> list[str]:
        """All registered paths in first-use order."""
        return list(self._indexes)


def symbol_ref(symbol: Symbol, files: FileTable) -> dict[str, object]:
    """Compact reference to a declaration: handle, name, kind, file, line."""
    return {
        "h": symbol_handle(symbol.id),
        "n": symbol.name,
        "k": str(symbol.kind),
        "f": files.index(symbol.file_path),
        "l": symbol.start_line,
    }
