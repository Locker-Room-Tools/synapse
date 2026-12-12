"""Exercise alias identity and eviction against the real SQLite read projections."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from research.context.aliases import Aliases
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.models import Confidence, SourceFile, Symbol, SymbolKind


def _insert(index: SymbolIndex, stable_id: str, file_path: str) -> None:
    index.upsert_file(
        SourceFile(
            id=file_path,
            path=file_path,
            language="python",
            project_root=None,
            content_hash="digest",
            indexed_at="2026-12-12T00:00:00+00:00",
        )
    )
    index.replace_symbols_for_file(
        file_path,
        [
            Symbol(
                id=stable_id,
                language="python",
                kind=SymbolKind.FUNCTION,
                native_kind="function_definition",
                name="func",
                qualified_name="func",
                file_path=file_path,
                container_id=None,
                start_line=1,
                end_line=2,
                start_byte=0,
                end_byte=20,
                signature=None,
                source="test",
                confidence=Confidence.HIGH,
            )
        ],
        [],
    )


def _payload(*stable_ids: str) -> dict[str, Any]:
    return {"matches": [{"h": symbol_handle(stable_id)} for stable_id in stable_ids]}


def test_aliases_round_trip_visible_handles_only(tmp_path: Path) -> None:
    index = SymbolIndex(tmp_path / "index.sqlite")
    for stable_id in ("a", "b", "hidden"):
        _insert(index, stable_id, f"{stable_id}.py")
    first, second = symbol_handle("a"), symbol_handle("b")
    payload = {
        **_payload("a"),
        "weak": [{"h": second}],
        "map": {"entrypoints": [{"h": first}, {"p": "b.py"}]},
        "symbols": [
            {
                "h": second,
                "parent": {"h": first},
                "callees": [[first, "func"], [None, "unknown"]],
            }
        ],
        "continuations": [{"h": first, "src": {"next": "c_opaque"}}],
        "coverage": {"source_truncated": [second]},
    }
    aliases = Aliases(tmp_path, capacity=2)
    with index.read_session() as reads:
        encoded = aliases.encode(tmp_path, reads, payload)
        selector = encoded["matches"][0]["h"]
        peer = encoded["weak"][0]["h"]
        assert type(selector) is type(peer) is int
        assert encoded["symbols"][0]["callees"] == [[selector, "func"], [None, "unknown"]]
        assert encoded["coverage"]["source_truncated"] == [peer]
        assert aliases.restore(tmp_path, reads, encoded) == payload
        assert aliases.decode(tmp_path, reads, encoded["session"], [selector, peer]) == (
            first,
            second,
        )
        with pytest.raises(ValueError):
            aliases.decode(tmp_path, reads, encoded["session"], [max(selector, peer) + 1])


def test_capacity_evicts_without_recycling_aliases(tmp_path: Path) -> None:
    index = SymbolIndex(tmp_path / "index.sqlite")
    for stable_id in ("a", "b", "c"):
        _insert(index, stable_id, f"{stable_id}.py")
    aliases = Aliases(tmp_path, capacity=2)
    with index.read_session() as reads:
        first = aliases.encode(tmp_path, reads, _payload("a", "b"))
        a, b = [entry["h"] for entry in first["matches"]]
        session = first["session"]
        with pytest.raises(ValueError, match="capacity"):
            aliases.encode(tmp_path, reads, _payload("a", "b", "c"))
        assert aliases.restore(tmp_path, reads, first) == _payload("a", "b")
        second = aliases.encode(tmp_path, reads, _payload("c", "a"))
        c, retained_a = [entry["h"] for entry in second["matches"]]
        assert retained_a == a
        with pytest.raises(ValueError, match="evicted"):
            aliases.decode(tmp_path, reads, session, [a, b])
        third = aliases.encode(tmp_path, reads, _payload("b"))
        new_b = third["matches"][0]["h"]
        assert new_b > max(a, b, c)
        assert aliases.restore(tmp_path, reads, third) == _payload("b")


def test_bound_alias_rejects_transplant_even_when_integer_is_valid(tmp_path: Path) -> None:
    index = SymbolIndex(tmp_path / "index.sqlite")
    _insert(index, "a", "a.py")
    _insert(index, "b", "b.py")
    first, second = Aliases(tmp_path), Aliases(tmp_path)
    with index.read_session() as reads:
        payload = first.encode(tmp_path, reads, _payload("a"))
        other = second.encode(tmp_path, reads, _payload("b"))
        assert payload["matches"][0]["h"] == other["matches"][0]["h"] == 0
        bound = first.bind_payload(payload)
        assert second.bind_payload(other) != bound
        assert "session" not in bound
        assert first.unbind_payload(bound) == payload
        with pytest.raises(ValueError, match="foreign"):
            second.unbind_payload(bound)
        selector = bound["matches"][0]["h"]
        for malformed in (selector[:-1], selector + "0", selector + "X", 0, "0" * 60):
            with pytest.raises(ValueError):
                first.unbind(malformed)


def test_decode_rejects_replaced_identity_and_respects_pinned_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "index.sqlite"
    index = SymbolIndex(path)
    _insert(index, "old", "file.py")
    writer = SymbolIndex(path)
    aliases = Aliases(tmp_path)
    with index.read_session() as reads:
        encoded = aliases.encode(tmp_path, reads, _payload("old"))
        selector = encoded["matches"][0]["h"]
        session = encoded["session"]
        _insert(writer, "new", "file.py")
        assert aliases.decode(tmp_path, reads, session, [selector]) == (symbol_handle("old"),)
    with index.read_session() as reads, pytest.raises(ValueError, match="stale"):
        aliases.decode(tmp_path, reads, session, [selector])

    # Force the old handle onto a different row to test complete identity validation.
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "UPDATE symbols SET handle = ? WHERE id = ?", (symbol_handle("old"), "new")
        )
    with index.read_session() as reads, pytest.raises(ValueError, match="stale"):
        aliases.restore(tmp_path, reads, encoded)


def test_decode_rejects_previous_session_and_identical_workspace_clone(tmp_path: Path) -> None:
    path = tmp_path / "index.sqlite"
    index = SymbolIndex(path)
    _insert(index, "a", "a.py")
    aliases = Aliases(tmp_path)
    restart = Aliases(tmp_path)
    clone_root = tmp_path / "clone"
    clone_root.mkdir()
    clone_path = clone_root / path.name
    shutil.copyfile(path, clone_path)
    clone_aliases = Aliases(clone_root)
    with index.read_session() as reads, SymbolIndex(clone_path).read_session() as clone_reads:
        encoded = aliases.encode(tmp_path, reads, _payload("a"))
        selector = encoded["matches"][0]["h"]
        session = encoded["session"]
        fresh = restart.encode(tmp_path, reads, _payload("a"))
        cloned = clone_aliases.encode(clone_root, clone_reads, _payload("a"))
        assert len({session, fresh["session"], cloned["session"]}) == 3
        with pytest.raises(ValueError, match="expired"):
            restart.decode(tmp_path, reads, session, [selector])
        with pytest.raises(ValueError, match="foreign"):
            aliases.decode(clone_root, clone_reads, session, [selector])
        with pytest.raises(ValueError, match="expired"):
            clone_aliases.decode(clone_root, clone_reads, session, [selector])


@pytest.mark.parametrize("invalid", [True, False, None, -1, 0.0, "0", "s_wrong", {}])
def test_decode_rejects_invalid_mixed_selectors(tmp_path: Path, invalid: object) -> None:
    index = SymbolIndex(tmp_path / "index.sqlite")
    _insert(index, "a", "a.py")
    aliases = Aliases(tmp_path)
    with index.read_session() as reads:
        encoded = aliases.encode(tmp_path, reads, _payload("a"))
        selector = encoded["matches"][0]["h"]
        session = encoded["session"]
        for symbols in ([], [selector, invalid], [selector] * 9):
            with pytest.raises(ValueError):
                aliases.decode(tmp_path, reads, session, symbols)
        for invalid_session in (None, True, 0, ""):
            with pytest.raises(ValueError):
                aliases.decode(tmp_path, reads, invalid_session, [selector])
