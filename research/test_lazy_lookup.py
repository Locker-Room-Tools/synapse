import os
from pathlib import Path

import pytest

from research.lazy_lookup import assert_parity, lookup, read_preview
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation.preview import MAX_FILE_BYTES
from synapse.core.workspace import db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="requires POSIX no-follow reads")


def test_content_match_round_trips_into_global_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "index"))
    root = tmp_path / "src"
    root.mkdir()
    (root / "Wanted.py").write_text("# A mention of Wanted in the expected filename.\n")
    definition = root / "container.py"
    definition.write_text("@decorator\nclass Wanted:\n    pass\n")
    (root / "elsewhere.py").write_text("class Wanted:\n    pass\n")

    report = lookup(root, "Wanted")
    assert (report.coverage, report.stop) == ("partial", "first-verified-file")
    assert (report.discovered_files, report.scanned_files, report.parsed_files) == (3, 2, 2)
    [(entry, preview)] = report.entries
    assert entry.symbol.file_path == "container.py"
    assert preview.source is not None
    assert "class Wanted:" in preview.source.text
    assert preview.relations == "pending"
    assert read_preview(root, entry) == preview

    index_workspace(root, force=True)
    index = SymbolIndex(db_file_path(root))
    assert len(index.get_definition("Wanted")) == 2
    assert_parity(root, index, report)

    definition.write_text("\n@decorator\nclass Wanted:\n    pass\n")
    stale = read_preview(root, entry)
    assert stale.status == "stale"
    assert stale.source is None
    [(updated_entry, updated_preview)] = lookup(root, "Wanted").entries
    assert updated_entry.digest != entry.digest
    assert updated_preview.source is not None
    assert updated_preview.source.start_line == preview.source.start_line + 1
    definition.unlink()
    assert read_preview(root, entry).status == "unavailable"


def test_limits_keep_misses_partial(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("# Needle\n")
    (tmp_path / "b.py").write_text("needle_example = 1  # Needle\n")
    (tmp_path / "c.py").write_text("class Needle:\n    pass\n")

    file_limited = lookup(tmp_path, "Needle", scan_limit=1)
    assert file_limited.stop == "scan-limit"
    assert file_limited.scanned_files == 1
    assert not file_limited.entries
    parse_limited = lookup(tmp_path, "Needle", parse_limit=1)
    assert parse_limited.stop == "parse-limit"
    assert parse_limited.parsed_files == 1
    assert not parse_limited.entries
    missing = lookup(tmp_path, "DoesNotExist")
    assert missing.stop == "candidate-list-exhausted"
    assert not missing.entries
    assert {file_limited.coverage, parse_limited.coverage, missing.coverage} == {"partial"}


def test_skips_oversized_and_symlinked_source(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("class Wanted:\n    pass\n" + "#" * MAX_FILE_BYTES)
    real = tmp_path / "real.txt"
    real.write_text("class Wanted:\n    pass\n")
    (tmp_path / "b.py").symlink_to(real)
    report = lookup(tmp_path, "Wanted")
    assert not report.entries
    assert report.oversized_files == 1
    assert report.unavailable_files == 1
    assert report.parsed_files == 0


def test_reopen_rejects_replaced_parent_directory(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "file.py").write_text("class Wanted:\n    pass\n")
    [(entry, _)] = lookup(tmp_path, "Wanted").entries
    original = tmp_path / "original"
    source.rename(original)
    source.symlink_to(original, target_is_directory=True)
    assert read_preview(tmp_path, entry).status == "unavailable"
