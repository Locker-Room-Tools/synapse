"""Offline-only access to installed tree-sitter grammars."""

import hashlib
from functools import cache
from pathlib import Path

import tree_sitter_c_sharp
from tree_sitter import Language
from tree_sitter_language_pack import cache_dir, downloaded_languages, get_language

from synapse.core.languages.registry import to_treesitter_name

CSHARP_GRAMMAR = "csharp"


class GrammarNotInstalledError(RuntimeError):
    """Raised when parsing requires a grammar that is not available locally."""


@cache
def get_installed_language(name: str) -> Language:
    """Load an installed grammar without allowing an implicit network download."""
    if name == CSHARP_GRAMMAR:
        return Language(tree_sitter_c_sharp.language())
    if name not in frozenset(downloaded_languages()):
        msg = (
            f"Tree-sitter grammar {name!r} is not installed. "
            "Run 'synapse grammars install' before indexing."
        )
        raise GrammarNotInstalledError(msg)
    return get_language(name)


def grammar_fingerprint(languages: list[str]) -> str:
    """Identify local parser binaries without invoking the grammar downloader."""
    digest = hashlib.sha256()
    for name in sorted({to_treesitter_name(lang) for lang in languages}):
        if name == CSHARP_GRAMMAR:
            paths = list(Path(tree_sitter_c_sharp.__file__).parent.glob("_binding.*"))
        else:
            directory = Path(cache_dir())
            paths = [
                p
                for p in directory.iterdir()
                if p.stem.removeprefix("lib")
                in (f"tree_sitter_{name}", f"tree_sitter_{name}_orchard")
            ]
        binaries = [p for p in paths if p.suffix in (".so", ".dylib", ".dll", ".pyd")]
        if len(binaries) != 1:
            raise ValueError("Cannot identify the installed grammar")
        digest.update(name.encode())
        with binaries[0].open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()
