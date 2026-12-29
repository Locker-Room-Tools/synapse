"""Position lookup requires one current call from the approved provider."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_call_use, inspect_symbols
from synapse.core.semantics import Evidence, Location, Snapshot
from synapse.core.watch import SemanticWorkspace
from synapse.core.workspace import db_path


@pytest.mark.parametrize(
    ("provider", "languages", "file", "raw"),
    [
        (
            "Pyright",
            ("python",),
            "app.py",
            b"# app\ndef run(): return leaf()\ndef leaf(): return 7\n",
        ),
        (
            "Roslyn",
            ("csharp",),
            "App.cs",
            b"class App {\nstatic int run() => leaf();\nstatic int leaf() => 7; }\n",
        ),
        (
            "rust-analyzer",
            ("rust",),
            "lib.rs",
            b"// app\nfn run() -> i32 { leaf() }\nfn leaf() -> i32 { 7 }\n",
        ),
        ("go/packages", ("go",), "app.go", b"package app\nfunc run() { leaf() }\nfunc leaf() {}\n"),
        (
            "TypeScript",
            ("typescript", "tsx"),
            "app.ts",
            b"// app\nfunction run() { leaf() }\nfunction leaf() {}\n",
        ),
        (
            "TypeScript",
            ("typescript", "tsx"),
            "app.tsx",
            b"// app\nfunction run() { leaf() }\nfunction leaf() {}\n",
        ),
        (
            "TypeScript",
            ("typescript", "tsx", "javascript"),
            "app.js",
            b"// app\nfunction run() { leaf() }\nfunction leaf() {}\n",
        ),
    ],
)
def test_published_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    languages: tuple[str, ...],
    file: str,
    raw: bytes,
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / file).write_bytes(raw)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        symbols = {s.name: s for s in reads.list_symbols_for_file(file)}
    snap = Snapshot.capture(
        root, {file: raw}, provider=provider, version="1", build="test", generation="one"
    )
    start = raw.index(b"leaf")
    dest = raw.rindex(b"leaf")
    owner = raw.index(b"run")
    fact = Evidence(
        snap,
        Location(file, start, start + 4, ()),
        "call",
        "leaf",
        (Location(file, dest, dest + 4, ()),),
        Location(file, owner, owner + 3, ()),
    )
    host = Mock(spec=SemanticWorkspace, root=root, provider=provider, path_languages=languages)
    host.current.return_value = snap
    request = InspectRequest((symbols["run"].id,), line=2)
    window = json.loads(inspect_symbols(index, request, workspace_root=root))["window"]
    (site,) = window["calls"]
    assert site == {"name": "leaf", "column": raw.splitlines()[1].index(b"leaf") + 1}
    column = site["column"]
    host.at.return_value = (fact,)
    hit = json.loads(inspect_call_use(index, host, symbols["run"].id, 2, column))
    assert hit["definition"]["h"] == symbol_handle(symbols["leaf"].id)
    assert hit["coverage"]["scope"] == f"saved-{languages[0]}-definition"
    host.at.return_value = (fact, fact)
    miss = json.loads(inspect_call_use(index, host, symbol_handle(symbols["run"].id), 2, column))
    assert miss["definition_rejected"] == "ambiguous" and "definition" not in miss
    if file == "app.js":
        host.path_languages = ("typescript", "tsx")
        result = json.loads(inspect_call_use(index, host, symbols["run"].id, 2, column))
        assert result["definition_rejected"] == "unsupported-site"
