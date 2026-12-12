"""Structural call evidence for ordinary C translation units."""

import json
from pathlib import Path

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import extract_references, index_workspace, parse_source
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.watch import WatchWorker
from synapse.core.workspace import db_path

SINK = "static int sink(void) { return 1; }\n"
RUN = "int run(void) { return sink(); }\n"


@pytest.mark.parametrize(
    "source",
    [
        RUN,
        RUN + SINK,
        "int sink(void);\n" + RUN,
        SINK + SINK + RUN,
        "#ifdef ENABLE\n" + SINK + "#endif\n" + RUN,
        SINK + "#if ENABLE\n" + RUN + "#endif\n",
        SINK + "int run(void) {\n#if ENABLE\nreturn sink();\n#endif\nreturn 0;\n}",
        SINK + '#include "override.h"\n' + RUN,
        SINK + "#define sink() 1\n" + RUN,
        SINK + "#define sink other\n" + RUN,
        SINK + "int run(int sink(void)) { return sink(); }",
        SINK + "int run(int (*sink)(void)) { return sink(); }",
        SINK + "int run(void) { int (*sink)(void) = other; return sink(); }",
        SINK + "int run(void) { int x, (*sink)(void); return sink(); }",
        SINK + "int run(void) { Callback sink = other; return sink(); }",
        SINK + "int run(void) { return api->sink(); }",
        SINK + "int run(void) { return sizeof sink(); }",
        SINK + "int run(void) { return _Generic(sink(), int: 1); }",
        SINK + "int run(void) { return MAYBE(sink()); }",
        SINK + "int run(void) { int broken = ; return sink(); }",
        "int sink(void) { return +; }\n" + RUN,
        SINK + "#define BIND(fn) int (*fn)(void) = other\nint run(void){BIND(sink);return sink();}",
        SINK + "#define BIND int (*sink)(void) = other\nint run(void){BIND;return sink();}",
        SINK + "#define NAME sink\nint run(void){int (*NAME)(void)=other;return sink();}",
        SINK + "int before(void){\n#define sink other\nreturn 0;\n}\n" + RUN,
    ],
)
def test_unproven_c_site_retains_neutral_reference(tmp_path: Path, source: str) -> None:
    parsed = parse_source(tmp_path / "main.c", "c", source.encode(), tmp_path)
    (site,) = [r for r in parsed.references if r.name == "sink"]
    assert site.usage_kind is None
    assert site.local_target_id is None


@pytest.mark.parametrize(
    "prefix", ["", '#include "prefix.h"\n', "static int sink(void);\n", "int bad(void){x = ;}\n"]
)
def test_c_proof_requires_clean_endpoints(tmp_path: Path, prefix: str) -> None:
    path = tmp_path / "main.c"
    source = prefix + SINK + "int run(void) { int result = sink(); return result; }"
    data = source.encode("utf-8")
    path.write_bytes(data)
    parsed = parse_source(path, "c", data, tmp_path)
    (sink,) = [s for s in parsed.symbols if s.name == "sink"]
    (call,) = [r for r in parsed.references if r.name == "sink"]
    assert call.usage_kind == "invocation"
    assert call.local_target_id == sink.id
    assert extract_references(path, "c", parsed.symbols, tmp_path) == parsed.references


def test_c_navigation_tracks_the_local_definition_and_macro_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "src"
    root.mkdir()
    path = root / "main.c"
    path.write_text(SINK + RUN)
    (root / "other.c").write_text(SINK)
    index_workspace(root, force=True)
    index = SymbolIndex(db_path(root))
    sinks = {s.file_path: s for s in index.get_definition("sink")}
    assert set(sinks) == {"main.c", "other.c"}
    worker = WatchWorker(root)
    for macro in ("", "#define sink() 0\n", ""):
        path.write_text(SINK + macro + RUN)
        worker.apply_batch(reindex_paths=[path.name], remove_paths=[])
        (run,) = index.get_definition("run")
        for name, sink in sinks.items():
            request = InspectRequest((run.id, sink.id), mode="path")
            data = json.loads(inspect_symbols(index, request, workspace_root=root))
            expected = not macro and name == "main.c"
            assert data["status"] == ("found" if expected else "not-found")
        with index.read_session() as reads:
            graph = reads.file_graph(path.name)
        assert not index_workspace(root, force=True).failed_files
        with index.read_session() as reads:
            assert graph == reads.file_graph(path.name)


def test_c_indirect_context_is_specific_to_each_call(tmp_path: Path) -> None:
    source = (
        SINK
        + """int run(void) {
    sink();
    WRAP(1 + (sink()));
    int size = sizeof (1 + sink());
#ifndef SKIP
    sink();
#endif
    return (sink());
}
"""
    )
    parsed = parse_source(tmp_path / "main.c", "c", source.encode(), tmp_path)
    (target,) = [s for s in parsed.symbols if s.name == "sink"]
    assert [
        (r.start_line, r.usage_kind, r.local_target_id)
        for r in parsed.references
        if r.name == "sink"
    ] == [
        (3, "invocation", target.id),
        (4, None, None),
        (5, None, None),
        (7, None, None),
        (9, "invocation", target.id),
    ]
