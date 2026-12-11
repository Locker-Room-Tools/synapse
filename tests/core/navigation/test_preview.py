"""Cold preview coverage, source verification, and handle parity."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import ParsedSource, index_workspace, parse_source
from synapse.core.navigation import OrientRequest, preview_orientation
from synapse.core.navigation import preview as preview_module
from synapse.core.workspace import db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="requires POSIX no-follow reads")


def _preview(root: Path, *terms: str, scope: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(preview_orientation(root, OrientRequest(terms, scope)))
    assert payload["coverage"]["scope"] == "cold-preview"
    assert payload["coverage"]["partial"] is True
    assert payload["coverage"]["relations"] == "pending"
    return payload


def test_preview_prioritizes_production_and_round_trips_into_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "project"
    for parent in ("extensions", "src", "tests"):
        folder = root / parent
        folder.mkdir(parents=True)
        (folder / "wanted.py").write_text("class Wanted:\n    pass\n", encoding="utf-8")
    (root / "src" / "defining.py").write_text("def Second():\n    pass\n", encoding="utf-8")
    (root / "example.py").write_text("# def Second():\nSecond()\n", encoding="utf-8")

    payload = _preview(root, "Wanted", "Second")
    wanted, second, *_ = payload["matches"]
    assert wanted["n"] == "Wanted"
    assert payload["files"][wanted["f"]] == "src/wanted.py"
    assert wanted["src"]["text"] == "class Wanted:\n    pass"
    assert second["n"] == "Second"
    assert payload["files"][second["f"]] == "src/defining.py"
    assert not db_file_path(root).exists()
    assert payload["coverage"]["stop"] == "terms-covered"

    index_workspace(root, force=True)
    with SymbolIndex(db_file_path(root)).read_session() as reader:
        indexed = reader.get_symbols_by_handles([wanted["h"], second["h"]])
        assert indexed[wanted["h"]].file_path == "src/wanted.py"
        assert indexed[second["h"]].file_path == "src/defining.py"


def test_preview_scopes_literal_files_and_ignores_imports(
    tmp_path: Path,
) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "decl.py").write_text("from somewhere import Wanted\n", encoding="utf-8")
    (tmp_path / "pkg" / "empty.py").write_text("# no declarations\n", encoding="utf-8")
    (tmp_path / "outside.py").write_text("class Wanted:\n    pass\n", encoding="utf-8")
    (tmp_path / "pkg" / "ignored.py").write_text("class Wanted:\n    pass\n", encoding="utf-8")
    (tmp_path / ".synapseignore").write_text("pkg/ignored.py\n", encoding="utf-8")

    payload = _preview(tmp_path, "Wanted", "pkg/empty.py", scope="./pkg/")
    assert payload["coverage"]["discovered_files"] == 2
    assert payload["matches"] == []
    assert payload["files"] == ["pkg/empty.py"]
    assert payload["file_matches"] == [{"f": 0, "t": "pkg/empty.py", "d": 0}]
    assert payload["unmatched_terms"] == ["Wanted"]


def test_preview_recovers_lines_after_form_feed_and_crlf(tmp_path: Path) -> None:
    (tmp_path / "decl.py").write_bytes(
        b"# Form feed\x0c then vertical tab\x0b\r\n\r\ndef Wanted():\r\n    pass\r\n"
    )
    payload = _preview(tmp_path, "Wanted")
    [match] = payload["matches"]
    assert match["src"] == {"lines": [3, 4], "text": "def Wanted():\n    pass", "truncated": False}


def test_preview_rejects_replaced_source_and_unsafe_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    external = tmp_path / "external"
    external.mkdir()
    external_file = external / "source.py"
    external_file.write_text("class Wanted:\n    pass\n", encoding="utf-8")
    (root / "linked.py").symlink_to(external_file)
    (root / "directory").symlink_to(external, target_is_directory=True)
    os.mkfifo(root / "pipe.py")
    source = root / "decl.py"
    source.write_text("class Wanted:\n    pass\n", encoding="utf-8")

    def replace_source(
        path: Path, language: str, data: bytes, workspace_root: Path | None = None
    ) -> ParsedSource:
        parsed = parse_source(path, language, data, workspace_root)
        source.write_text("# new contents\n", encoding="utf-8")
        return parsed

    monkeypatch.setattr(preview_module, "parse_source", replace_source)
    payload = _preview(root, "Wanted")
    assert payload["matches"] == []
    assert payload["coverage"]["unavailable_files"] == 2
    assert payload["coverage"]["stale_files"] == 1
    assert payload["coverage"]["discovered_files"] == 3


def test_preview_limits_keep_coverage_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.py").write_text("class Wanted:\n    pass\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("class Wanted:\n    pass\n", encoding="utf-8")
    monkeypatch.setattr(preview_module, "MAX_SCAN_BYTES", 10)
    payload = _preview(tmp_path, "Wanted")
    assert payload["coverage"]["stop"] == "byte-limit"
    assert payload["coverage"]["bytes_read"] == 10
    assert payload["matches"] == []

    monkeypatch.setattr(preview_module, "MAX_SCAN_BYTES", 100_000)
    monkeypatch.setattr(preview_module, "MAX_SCAN_FILES", 1)
    payload = _preview(tmp_path, "Absent")
    assert payload["coverage"]["scanned_files"] == 1
    assert payload["coverage"]["stop"] == "scan-limit"
    assert payload["matches"] == []


def test_preview_prioritizes_declarations_over_literal_mentions(tmp_path: Path) -> None:
    for number in range(preview_module.MAX_PARSE_FILES + 1):
        (tmp_path / f"a{number}.py").write_text("register(Wanted)\n", encoding="utf-8")
    (tmp_path / "z.py").write_text("def Wanted():\n    pass\n", encoding="utf-8")

    payload = _preview(tmp_path, "Wanted")
    assert payload["files"] == ["z.py"]
    assert payload["coverage"]["parsed_files"] == 1
    assert payload["matches"][0]["n"] == "Wanted"


def test_preview_with_wide_matches_stays_inside_hard_wire_budget(tmp_path: Path) -> None:
    (tmp_path / "decl.py").write_text(
        "\n".join(f"class C{n}:  # {'\\' * 170}\n    pass" for n in range(12)), encoding="utf-8"
    )
    terms = tuple(f"C{n}" for n in range(12))
    result = preview_orientation(tmp_path, OrientRequest(terms, token_budget=10_000))
    payload = json.loads(result)
    assert len(result) <= 3200
    assert payload["matches"]
    assert payload["budget"]["budget_tokens"] == 800
    assert payload["payload_complete"] is False
    assert payload["coverage"]["omitted"] > 0
    assert payload["coverage"]["returned"] == len(payload["matches"])
