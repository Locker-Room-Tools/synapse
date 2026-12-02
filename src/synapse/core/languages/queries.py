"""Declarative tree-sitter query loading (the language-agnostic seam)."""

from collections.abc import Iterator
from importlib import resources
from importlib.resources.abc import Traversable
from types import MappingProxyType

from synapse.core.languages.registry import query_dir

QUERY_ROOT = resources.files("synapse") / "queries"


def _iter_query_files(node: Traversable, prefix: str = "") -> Iterator[tuple[str, bytes]]:
    for child in sorted(node.iterdir(), key=lambda item: item.name):
        name = f"{prefix}{child.name}"
        if child.is_dir():
            yield from _iter_query_files(child, f"{name}/")
        elif child.name.endswith(".scm"):
            yield name, child.read_bytes()


# An installed package can be replaced while its MCP server or watcher is running.
# Keep the query bytes paired with the parser code loaded by this process.
PACKAGED_QUERIES = MappingProxyType(dict(_iter_query_files(QUERY_ROOT)))


def load_query(language: str, name: str) -> str:
    """Return the tree-sitter query source for a language and query name."""
    key = f"{query_dir(language)}/{name}.scm"
    content = PACKAGED_QUERIES.get(key)
    if content is None:
        msg = f"Missing query file for language={language!r}, name={name!r}: {QUERY_ROOT / key}"
        raise FileNotFoundError(msg)
    query_text = content.decode("utf-8").strip()
    if not query_text:
        msg = f"Empty query file for language={language!r}, name={name!r}: {QUERY_ROOT / key}"
        raise ValueError(msg)
    return query_text
