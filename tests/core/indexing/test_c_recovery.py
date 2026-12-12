"""Modifier evidence and conditional declaration recovery in the C grammar."""

from pathlib import Path

import pytest

from synapse.core.indexing import extract_references, index_workspace, parse_file, parse_source
from synapse.core.watch import WatchWorker


@pytest.mark.parametrize(
    "functions",
    [
        "int PUBLIC sink(void){return 1;} int PUBLIC run(void){return sink();}",
        "private int sink(void){return 1;} private void run(void){sink();}",
        "int *API sink(void){return 0;} int *API run(void){return sink();}",
        "int sink(void){struct State QUAL *s; return 0;} "
        "int run(void){struct State QUAL *s; return sink();}",
        "local int helper(void){return 1;} local int first(void){return 2;} "
        "local size_t sink(void){return 1;} size_t API run(void){return sink();} "
        "int API second(void){return 2;}",
    ],
)
def test_repeated_modifiers_preserve_direct_binding(tmp_path: Path, functions: str) -> None:
    path = tmp_path / "lib.c"
    path.write_text(functions)
    parsed = parse_source(path, "c", functions.encode(), tmp_path)
    (sink,) = [s for s in parsed.symbols if s.name == "sink"]
    (call,) = [r for r in parsed.references if r.name == "sink"]
    assert call.usage_kind == "invocation"
    assert call.local_target_id == sink.id
    assert extract_references(path, "c", parsed.symbols, tmp_path) == parsed.references


@pytest.mark.parametrize(
    "source",
    [
        "int PRIVATE sink(void){return 0;} int run(void){return sink();}",
        "int extra sink(void){return 0;} int extra run(void){return sink();}",
        "int API sink(void){return 0;} int API run(void){int x = ; return sink();}",
        "int API sink(void){return 0;} int API run(int x,){return sink();}",
        "int API sink(void){return 0;} int API run(int (*sink)(void)){return sink();}",
        "int API sink(void){return 0;} int API run(void){return sizeof sink();}",
        "#define API other\nint API sink(void){return 0;} int API run(void){return sink();}",
        "int API sink(void){return 0;}\n#define sink() 0\nint API run(void){return sink();}",
        "int sink(void){struct S MARK *s; return 1;} int run(void){return sink();}",
        "int API sink(void){return 0;} int API run(void){struct S FAR *ptr; return sink();}",
        "int API sink(void){return 0;} int API run(void){\n#ifdef FLAG\nreturn sink();\n#endif\n}",
    ],
)
def test_modifier_does_not_hide_competing_evidence(tmp_path: Path, source: str) -> None:
    parsed = parse_source(tmp_path / "lib.c", "c", source.encode(), tmp_path)
    (site,) = [r for r in parsed.references if r.name == "sink"]
    assert site.usage_kind is None
    assert site.local_target_id is None


BROKEN = """/* λ */
int API first(int a){
if((a) && (
#ifdef FEATURE
 a ? 1 :
#endif
0)) {return 1;}
return 0;
}
int API second(void){return 1;}
int API third(void){return second();}
"""


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_conditional_recovery_keeps_original_byte_ranges(tmp_path: Path, newline: str) -> None:
    path = tmp_path / "lib.c"
    data = BROKEN.replace("\n", newline).encode()
    path.write_bytes(data)
    parsed = parse_source(path, "c", data, tmp_path)
    assert parsed.symbols == parse_file(path, "c", tmp_path)
    assert [s.name for s in parsed.symbols] == ["first", "second", "third"]
    first, second, third = parsed.symbols
    assert (first.start_line, first.end_line) == (2, 9)
    assert b"#ifdef FEATURE" in data[first.start_byte : first.end_byte]
    assert data[second.start_byte : second.end_byte] == b"int API second(void){return 1;}"
    assert (third.start_line, third.end_line) == (11, 11)
    assert extract_references(path, "c", parsed.symbols, tmp_path) == parsed.references
    (site,) = [r for r in parsed.references if r.name == "second"]
    assert site.from_symbol == third
    assert site.usage_kind is None


def test_c_recovery_watch_matches_rebuild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "src"
    root.mkdir()
    path = root / "lib.c"
    path.write_bytes(BROKEN.encode("utf-8"))
    index_workspace(root, force=True)
    worker = WatchWorker(root)
    for variant in (BROKEN.replace("#ifdef FEATURE", "").replace("#endif", ""), BROKEN):
        path.write_bytes(variant.encode("utf-8"))
        worker.apply_batch(reindex_paths=[path.name], remove_paths=[])
        with worker.index.read_session() as reads:
            graph = reads.file_graph(path.name)
        assert not index_workspace(root, force=True).failed_files
        with worker.index.read_session() as reads:
            assert reads.file_graph(path.name) == graph


def test_multiple_conditional_fragments_preserve_later_declarations(tmp_path: Path) -> None:
    second = BROKEN.replace("first", "fourth").replace("second", "fifth").replace("third", "sixth")
    source = (BROKEN + second.replace(" a ? 1 :", "  a ? 12345 :")).replace("\n", "\r\n").encode()
    path = tmp_path / "lib.c"
    path.write_bytes(source)
    parsed = parse_source(path, "c", source, tmp_path)
    assert parsed.symbols == parse_file(path, "c", tmp_path)
    assert [(s.name, s.start_line) for s in parsed.symbols] == [
        ("first", 2),
        ("second", 10),
        ("third", 11),
        ("fourth", 13),
        ("fifth", 21),
        ("sixth", 22),
    ]
    last = parsed.symbols[-1]
    assert source[last.start_byte : last.end_byte] == b"int API sixth(void){return fifth();}"
    assert all(r.usage_kind is None for r in parsed.references)
