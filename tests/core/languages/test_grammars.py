"""Tests for offline tree-sitter grammar loading."""

import hashlib
from pathlib import Path

import pytest

from synapse.core.languages import LANGUAGES, LanguageSpec, grammars


@pytest.mark.parametrize("name", ["python", "nushell"])
def test_get_installed_language_rejects_missing_grammar(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """The parse path fails locally instead of triggering an implicit download."""
    grammars.get_installed_language.cache_clear()
    monkeypatch.setattr(grammars, "downloaded_languages", lambda: [])

    with pytest.raises(grammars.GrammarNotInstalledError, match="synapse grammars install"):
        grammars.get_installed_language(name)


def test_get_installed_language_loads_cached_grammar(monkeypatch: pytest.MonkeyPatch) -> None:
    """A grammar reported by the local cache is delegated to the language pack."""
    sentinel = object()
    grammars.get_installed_language.cache_clear()
    monkeypatch.setattr(grammars, "downloaded_languages", lambda: ["python"])
    monkeypatch.setattr(grammars, "get_language", lambda name: sentinel)

    assert grammars.get_installed_language("python") is sentinel
    grammars.get_installed_language.cache_clear()


def test_csharp_loads_with_an_empty_pack_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    grammars.get_installed_language.cache_clear()
    monkeypatch.setattr(grammars, "downloaded_languages", lambda: [])

    assert grammars.get_installed_language("csharp").name == "c_sharp"


@pytest.mark.parametrize(("name", "stem"), [("vb", "vb_dotnet"), ("nushell", "nu")])
def test_pack_binary_alias_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, stem: str
) -> None:
    monkeypatch.setitem(LANGUAGES, "vb", LanguageSpec("vb", "vb", (".vb",), "vb"))
    monkeypatch.setattr(grammars, "cache_dir", lambda: str(tmp_path))
    binary = tmp_path / f"libtree_sitter_{stem}.dylib"
    with pytest.raises(ValueError, match="Cannot identify"):
        grammars.grammar_fingerprint([name])
    binary.write_bytes(b"first")
    expected = hashlib.sha256(name.encode() + hashlib.sha256(b"first").digest()).hexdigest()
    assert grammars.grammar_fingerprint([name]) == expected
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"other")
    replacement.replace(binary)
    assert grammars.grammar_fingerprint([name]) != expected
    (tmp_path / f"tree_sitter_{name}.dll").write_bytes(b"other")
    with pytest.raises(ValueError, match="Cannot identify"):
        grammars.grammar_fingerprint([name])


def test_existing_pack_names_keep_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(grammars, "cache_dir", lambda: str(tmp_path))
    (tmp_path / "libtree_sitter_python.so").write_bytes(b"py")
    (tmp_path / "tree_sitter_go_orchard.dll").write_bytes(b"go")
    (tmp_path / "tree_sitter_vb_dotnet.dll").write_bytes(b"vb")
    (tmp_path / "libtree_sitter_nu.so").write_bytes(b"nu")
    expected = hashlib.sha256()
    for name, content in ((b"go", b"go"), (b"python", b"py")):
        expected.update(name)
        expected.update(hashlib.sha256(content).digest())
    assert grammars.grammar_fingerprint(["python", "go", "go"]) == expected.hexdigest()
