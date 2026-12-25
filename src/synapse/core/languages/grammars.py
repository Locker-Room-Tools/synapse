"""Offline-only access to installed tree-sitter grammars."""

import hashlib
from functools import cache, lru_cache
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


@lru_cache(maxsize=128)
def _binary_digest(path: Path, identity: tuple[int, ...]) -> bytes:
    """Reuse a digest until the binary changes or is replaced."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def grammar_fingerprint(languages: list[str]) -> str:
    """Identify local parser binaries without invoking the grammar downloader."""
    digest = hashlib.sha256()
    for name in sorted({to_treesitter_name(lang) for lang in languages}):
        if name == CSHARP_GRAMMAR:
            paths = list(Path(tree_sitter_c_sharp.__file__).parent.glob("_binding.*"))
        else:
            directory = Path(cache_dir())
            stems = {f"tree_sitter_{name}", f"tree_sitter_{name}_orchard"}
            if name == "vb":
                stems.add("tree_sitter_vb_dotnet")
            elif name == "nushell":
                stems.add("tree_sitter_nu")
            paths = [p for p in directory.iterdir() if p.stem.removeprefix("lib") in stems]
        binaries = [p for p in paths if p.suffix in (".so", ".dylib", ".dll", ".pyd")]
        if len(binaries) != 1:
            raise ValueError("Cannot identify the installed grammar")
        digest.update(name.encode())
        info = binaries[0].stat()
        identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        digest.update(_binary_digest(binaries[0], identity))
    return digest.hexdigest()
