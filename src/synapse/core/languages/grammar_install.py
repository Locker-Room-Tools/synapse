"""Explicit installation of supported tree-sitter grammars."""

from tree_sitter_language_pack import Error as LanguagePackError
from tree_sitter_language_pack import downloaded_languages, prefetch

from synapse.core.languages.grammars import CSHARP_GRAMMAR, get_installed_language
from synapse.core.languages.registry import tree_sitter_language_names


def missing_grammars() -> tuple[str, ...]:
    """Return supported grammar names unavailable locally."""
    installed = {CSHARP_GRAMMAR, *downloaded_languages()}
    return tuple(name for name in tree_sitter_language_names() if name not in installed)


def install_grammars() -> tuple[str, ...]:
    """Prefetch pack grammars and return all supported grammar names."""
    grammar_names = tree_sitter_language_names()
    prefetch([name for name in grammar_names if name != CSHARP_GRAMMAR])
    get_installed_language.cache_clear()
    return grammar_names


__all__ = ["LanguagePackError", "install_grammars", "missing_grammars"]
