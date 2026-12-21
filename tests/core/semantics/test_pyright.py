"""Exercise call admission and the captured input boundary without a Pyright install."""

import asyncio
import json
import sys
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock

import pytest

from synapse.core.semantics import PyrightCalls, Snapshot
from synapse.core.semantics.lsp import Lsp
from synapse.core.semantics.pyright import _calls, _document, _stage

CONFIG = "pyrightconfig.json"
VERSION = f"{sys.version_info.major}.{sys.version_info.minor}"
RAW = 'def entry():\r\n    """🧭"""; return go()\r\nfrom lib import work as go\r\n'.encode(
    "utf-8-sig"
)
SOURCES = {
    CONFIG: json.dumps({"pythonVersion": VERSION}).encode(),
    "client.py": RAW,
    "lib.py": b"def work(): return 42\n",
}


def snapshot(root: Path) -> Snapshot:
    return Snapshot.capture(
        root, SOURCES, provider="Pyright", version="1.1.414", build=sys.executable, generation="one"
    )


def span(line: int, start: int, end: int) -> dict[str, dict[str, int]]:
    return dict(start=dict(line=line, character=start), end=dict(line=line, character=end))


@pytest.mark.parametrize(
    "case",
    [
        "alias",
        "wrong-owner",
        "wrong-column",
        "stub",
        "external",
        "ambiguous",
        "missing-site",
        "missing-import",
        "external-module",
        "stub-module",
        "ambiguous-module",
        "wrong-target",
        "wrong-file",
        "cycle",
    ],
)
def test_join_exact_owner_site_and_implementation(tmp_path: Path, case: str) -> None:
    snap = snapshot(tmp_path)
    uri = (tmp_path / "client.py").as_uri()
    target = (tmp_path / "lib.py").as_uri()
    documents = {uri: _document("client.py", RAW), target: _document("lib.py", SOURCES["lib.py"])}
    owner = dict(uri=uri, selectionRange=span(0, 4, 8 if case == "wrong-owner" else 9))
    site = span(1, 21, 23) if case != "wrong-column" else span(1, 23, 25)
    to = dict(uri=target, name="go", selectionRange=span(0, 4, 8))
    if case == "stub":
        to["uri"] = target + "i"
    elif case == "external":
        to["uri"] = "file:///external.py"
    edges = [dict(to=to, fromRanges=[site])]
    if case == "ambiguous":
        edges.append(dict(to=to | {"uri": "file:///external.py"}, fromRanges=[site]))
    server = AsyncMock(spec=Lsp)
    highlights = [dict(range=site), dict(range=span(2, 24, 26))]
    if case == "missing-site":
        highlights.pop(0)
    if case == "missing-import":
        highlights.pop()
    modules = [dict(uri=target)]
    if case == "external-module":
        modules = [dict(uri="file:///outside.py")]
    if case == "stub-module":
        modules = [dict(uri=target + "i")]
    if case == "ambiguous-module":
        modules.append(dict(uri=target + "i"))
    if case == "cycle":
        modules = [dict(uri=uri)]
    refs = [
        dict(
            uri=uri if case == "wrong-file" else target,
            range=span(0, 4, 7 if case == "wrong-target" else 8),
        )
    ]
    server.request.side_effect = [[owner], edges, highlights, modules, refs]
    batch = asyncio.run(_calls(server, snap, documents))
    key = ("client.py", RAW.index(b"go()"))
    if case != "alias":
        assert batch == {key: ()}
        return
    (fact,) = batch[key]
    assert [a.args[0] for a in server.request.await_args_list[2:]] == [
        "textDocument/documentHighlight",
        "textDocument/definition",
        "textDocument/references",
    ]
    assert server.request.await_args_list[3].args[1]["position"] == {"line": 2, "character": 5}
    assert server.request.await_args_list[4].args[1]["position"] == {"line": 2, "character": 16}
    assert fact.site.original == (1, 21, 1, 23)
    assert fact.owner and fact.owner.start == RAW.index(b"entry")
    assert fact.targets[0].file == "lib.py" and fact.targets[0].start == 4


@pytest.mark.parametrize("local", [True, False])
def test_follow_alias_only_through_captured_modules(tmp_path: Path, local: bool) -> None:
    sources = {
        **SOURCES,
        "bridge.py": b"from .pkg.lib import work as via\n",
        "client.py": b"from bridge import via as go\ndef entry(): return go()\n",
    }
    snap = Snapshot.capture(
        tmp_path,
        sources,
        provider="Pyright",
        version=PyrightCalls.VERSION,
        build=sys.executable,
        generation="one",
    )
    documents = {
        (tmp_path / f).as_uri(): _document(f, raw)
        for f, raw in sources.items()
        if f.endswith(".py")
    }
    caller, bridge, target = [(tmp_path / f).as_uri() for f in ("client.py", "bridge.py", "lib.py")]
    owner = dict(uri=caller, selectionRange=span(1, 4, 9))
    dest = dict(uri=target, name="go", selectionRange=span(0, 4, 8))
    server = AsyncMock(spec=Lsp)
    server.request.side_effect = [
        [owner],
        [dict(to=dest, fromRanges=[span(1, 20, 22)])],
        [dict(range=span(1, 20, 22)), dict(range=span(0, 26, 28))],
        [dict(uri=bridge)],
        [dict(uri=bridge, range=span(0, 29, 32))],
        [dict(uri=target if local else "file:///external.py")],
        [dict(uri=target, range=span(0, 4, 8))],
    ]
    batch = asyncio.run(_calls(server, snap, documents))
    facts = batch["client.py", sources["client.py"].index(b"go()")]
    assert bool(facts) == local
    assert server.request.await_args_list[5].args[1] == dict(
        textDocument=dict(uri=bridge), position=dict(line=0, character=10)
    )
    assert server.request.await_count == (7 if local else 6)


@pytest.mark.parametrize(
    "case",
    ["write", "read", "other-module", "other-location", "ambiguous", "other-mark", "no-kind"],
)
def test_module_attribute_write(tmp_path: Path, case: str) -> None:
    raw = 'if "🧭": lib.work = backup\nseen = lib.work\n'.encode("utf-8-sig")
    sources = SOURCES | {"setup.py": raw}
    snap = Snapshot.capture(
        tmp_path,
        sources,
        provider="Pyright",
        version=PyrightCalls.VERSION,
        build=sys.executable,
        generation="one",
    )
    docs = {
        (tmp_path / f).as_uri(): _document(f, data)
        for f, data in sources.items()
        if f.endswith(".py")
    }
    caller, target, setup = [(tmp_path / f).as_uri() for f in ("client.py", "lib.py", "setup.py")]
    module = dict(uri=target, range=span(0, 0, 0))
    write = span(0, 13, 17)
    read = span(1, 11, 15)
    site = span(1, 21, 23)
    owner = dict(uri=caller, selectionRange=span(0, 4, 9))
    dest = dict(uri=target, name="go", selectionRange=span(0, 4, 8))
    definitions = {
        "other-module": [dict(uri=caller, range=span(0, 0, 0))],
        "other-location": [dict(uri=target, range=span(0, 4, 8))],
        "ambiguous": [module, dict(uri=caller)],
    }.get(case, [module])
    server = AsyncMock(spec=Lsp)
    server.request.side_effect = [
        [owner],
        [dict(to=dest, fromRanges=[site])],
        [dict(range=site), dict(range=span(2, 24, 26))],
        [module],
        [
            dict(uri=target, range=span(0, 4, 8)),
            dict(uri=setup, range=read if case == "read" else write),
        ],
        definitions,
        [
            dict(range=read, kind=3),
            dict(range=write, kind={"no-kind": None, "other-mark": 2}.get(case, 3)),
        ],
    ]
    batch = asyncio.run(_calls(server, snap, docs))
    assert bool(batch["client.py", RAW.index(b"go()")]) == (case != "write")
    if case == "read":
        assert server.request.await_count == 5
    else:
        assert server.request.await_args_list[5].args == (
            "textDocument/definition",
            dict(textDocument=dict(uri=setup), position=dict(line=0, character=9)),
        )


def test_only_direct_top_level_calls() -> None:
    raw = b"""@replace
def wrapped(): return run()
async def later(): return run()
def stream(): yield run()
def declared(): ...
def entry(x=run()):
    def inner(): return run()
    cb = lambda: run()
    x.method()
    return direct()
"""
    (function,) = _document("client.py", raw).functions.values()
    assert not function.method and function.owner.start == raw.index(b"entry")
    (site,) = function.sites.values()
    assert site.start == raw.index(b"direct")


def test_method_sites_exclude_nested_and_decorated_bodies() -> None:
    raw = b"""class Client:
    def run(self, x=skip()):
        def inner(): return skip()
        f = lambda: skip()
        self.run()
        return direct()
    @replace
    def wrapped(self): return skip()
    async def later(self): return skip()
    def stream(self): yield skip()
    class Nested:
        def other(self): return skip()
@replace
class Wrapped:
    def other(self): return skip()
"""
    (function,) = _document("client.py", raw).functions.values()
    assert function.method and function.owner.start == raw.index(b"run")
    (site,) = function.sites.values()
    assert site.start == raw.index(b"direct")


@pytest.mark.parametrize("case", ["direct", "ambiguous-owner", "other-owner", "method-target"])
def test_method_can_only_be_the_caller(tmp_path: Path, case: str) -> None:
    raw = b"def run(): return 1\nclass Client:\n    def run(self): return run()\n"
    snap = Snapshot.capture(
        tmp_path,
        {"client.py": raw},
        provider="Pyright",
        version=PyrightCalls.VERSION,
        build=sys.executable,
        generation="one",
    )
    uri = (tmp_path / "client.py").as_uri()
    method = dict(uri=uri, name="run", selectionRange=span(2, 8, 11))
    function = dict(uri=uri, name="run", selectionRange=span(0, 4, 7))
    owners = {"ambiguous-owner": [method, function], "other-owner": [function]}
    edge = dict(to=method if case == "method-target" else function, fromRanges=[span(2, 26, 29)])
    server = AsyncMock(spec=Lsp)
    server.request.side_effect = [
        owners.get(case, [method]),
        [edge],
        [dict(range=span(2, 26, 29)), dict(range=span(0, 4, 7))],
    ]
    batch = asyncio.run(_calls(server, snap, {uri: _document("client.py", raw)}))
    key = "client.py", raw.rindex(b"run")
    if case != "direct":
        assert batch == {key: ()}
        return
    (fact,) = batch[key]
    assert fact.owner and fact.owner.original == (2, 8, 2, 11)
    assert fact.targets[0].original == (0, 4, 0, 7)


@pytest.mark.parametrize(
    "options",
    [
        dict(pythonVersion="2.7"),
        dict(extraPaths=["../"]),
        dict(stubPath="absent"),
        dict(extraPaths="lib"),
        dict(extends="../other.json"),
        dict(venv="local"),
        dict(typeCheckingMode="off"),
    ],
)
def test_reject_unsupported_environment(tmp_path: Path, options: dict[str, object]) -> None:
    config = json.dumps(dict(pythonVersion=VERSION) | options).encode()
    with pytest.raises(ValueError):
        _stage(tmp_path, SOURCES | {CONFIG: config})


def test_stage_only_captured_inputs(tmp_path: Path) -> None:
    root = tmp_path / "copy"
    root.mkdir()
    config = json.dumps(dict(pythonVersion=VERSION, stubPath="types", extraPaths=["src"])).encode()
    sources = SOURCES | {CONFIG: config, "types/api.pyi": b"", "src/value.py": b""}
    _stage(root, sources)
    assert (root / "client.py").read_bytes() == RAW
    for outside in ("../escape.py", str(tmp_path / "escape.py"), "marker.pth"):
        with pytest.raises(ValueError):
            _stage(root, sources | {outside: b""})
    assert not (tmp_path / "escape.py").exists()


def test_version_and_snapshot_checked_before_launch(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    server = tmp_path / "langserver.index.js"
    server.touch()
    package = tmp_path / "package.json"
    package.write_text('{"name":"pyright","version":"old"}')
    query = PyrightCalls(Path(sys.executable), server)
    snap = snapshot(root)
    with pytest.raises(ValueError, match="version"):
        query(snap, SOURCES, Event())
    package.write_text(json.dumps(dict(name="pyright", version=query.VERSION)))
    with pytest.raises(ValueError, match="snapshot"):
        query(snap, SOURCES | {"new.py": b""}, Event())
    local = root / "node"
    local.touch()
    with pytest.raises(ValueError, match="external"):
        PyrightCalls(local, server)(snap, SOURCES, Event())
    cancel = Event()
    cancel.set()
    assert query(snap, SOURCES, cancel) == {}
