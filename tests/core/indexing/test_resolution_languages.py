"""Language boundaries for candidate selection in full and incremental indexes."""

from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.indexing import index_workspace
from synapse.core.languages import resolution_languages
from synapse.core.watch.worker import WatchWorker


def _calls(worker: WatchWorker, path: str) -> list[tuple[str, str, str | None]]:
    with worker.index.read_session() as reads:
        return [
            tuple(row)
            for row in reads.connection.execute(
                "SELECT r.to_name,r.resolution,s.file_id FROM relations r "
                "LEFT JOIN symbols s ON s.id=r.to_symbol_id "
                "WHERE r.file_id=? AND r.kind='references' AND "
                "r.usage_kind IN ('invocation','object-creation') ORDER BY r.start_line",
                (path,),
            )
        ]


@pytest.mark.parametrize("watch", [False, True])
def test_foreign_methods_cannot_supply_a_missing_local_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    client = root / "client.py"
    client.write_text("def run(s: Sink):\n    s.save()\n")
    (root / "Lib.cs").write_text("class Sink { public void save() {} }")
    lib = root / "lib.py"
    index_workspace(root, force=True)
    worker = WatchWorker(root)
    assert _calls(worker, client.name) == [("save", "unresolved", None)]
    for add in (True, False):
        if add:
            lib.write_text("class Sink:\n    def save(self): pass\n")
        else:
            lib.unlink()
        if watch:
            worker.apply_batch(
                reindex_paths=[lib.name] if add else [],
                remove_paths=[] if add else [lib.name],
            )
        else:
            index_workspace(root)
        expected = ("save", "exact", lib.name) if add else ("save", "unresolved", None)
        assert _calls(worker, client.name) == [expected]
        index_workspace(root, force=True)
        assert _calls(worker, client.name) == [expected]


@pytest.mark.parametrize("ext", ["js", "tsx"])
def test_script_declarations_share_a_pool_without_python_competitors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ext: str
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    client = root / f"client.{ext}"
    client.write_text("function run() { sink() }")
    (root / "lib.ts").write_text("export function sink() {}")
    index_workspace(root)
    worker = WatchWorker(root)
    expected = [("sink", "unique-name", "lib.ts")]
    assert _calls(worker, client.name) == expected
    (root / "lib.py").write_text("def sink(): pass\n")
    with patch("synapse.core.indexing.references.parse_source") as parse:
        worker.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
        parse.assert_not_called()
    assert _calls(worker, client.name) == expected
    index_workspace(root, force=True)
    assert _calls(worker, client.name) == expected
    (root / "lib.ts").write_text("export function other() {}")
    worker.apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
    assert _calls(worker, client.name) == [("sink", "unresolved", None)]


@pytest.mark.parametrize("languages", [("java", "kotlin"), ("csharp", "fsharp"), ("cpp", "c")])
def test_related_languages_can_see_each_other(languages: tuple[str, str]) -> None:
    left, right = languages
    assert left in resolution_languages(right) and right in resolution_languages(left)
    assert "python" not in resolution_languages(left)


def test_creation_cannot_target_an_enclosing_property(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    lib = root / "Lib.cs"
    lib.write_text(
        "class Identity {}\nclass Grid {\n"
        "    Identity Identity => null;\n"
        "    Identity Create() => new Identity();\n}\n"
    )
    index_workspace(root)
    worker = WatchWorker(root)
    assert _calls(worker, lib.name) == [("Identity", "unresolved", None)]
    lib.write_text("class Identity {}\nclass Grid { Identity Create() => new Identity(); }")
    worker.apply_batch(reindex_paths=[lib.name], remove_paths=[])
    assert _calls(worker, lib.name) == [("Identity", "unique-name", lib.name)]
