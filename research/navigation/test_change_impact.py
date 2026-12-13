"""Small Git replay with known declaration changes and test paths."""

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from research.navigation import change_impact, review_git
from research.navigation.change_impact import impact
from research.navigation.review_factories import candidates as factory_candidates
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens
from synapse.core.workspace import db_file_path


def _git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.check_output(
        ["git", "-c", "core.hooksPath=/dev/null", *args], cwd=root, input=data
    )


def _commit(root: Path) -> None:
    _git(root, "add", ".")
    _git(
        root,
        "-c",
        "user.name=Replay",
        "-c",
        "user.email=replay@example.org",
        "commit",
        "-qm",
        "base",
        "--no-gpg-sign",
    )


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    _git(repo, "init", "-q")
    return repo


def test_checkout_impact(root: Path) -> None:
    tests = root / "tests"
    module = tests / "test_unit.py"
    source = (
        "def target(): return 1\n"
        "def helper(): return target()\n"
        "def test_direct(): target()\n"
        "def test_nested(): helper()\n"
        "def test_ref(): return target\n"
        "def test_other(): pass\n"
        "def update(value): return value\n"
        "def obsolete(): pass\n"
    )
    module.write_text(source)
    (root / "old.py").write_text("def moved(): pass\n")
    (root / "gone.py").write_text("def removed(): pass\n")
    (tests / "test_possible.py").write_text("def test_possible(): target()\n")
    _commit(root)
    _git(root, "mv", "old.py", "new.py")
    (root / "gone.py").unlink()
    module.write_text(source.replace("return 1", "return 2"))
    _git(root, "add", "tests")
    module.write_text(
        module.read_text()
        .replace("update(value)", "update(value=1)")
        .replace("def obsolete(): pass\n", "")
    )
    (root / "extra.py").write_text("def fresh(): pass\n")
    (root / "notes.md").write_text("unindexed\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    report: dict[str, Any] = impact(root, "HEAD", index)
    assert not report["coverage"]["exhaustive"] and not report["coverage"]["files_omitted"]
    symbols = {s["name"]: s for f in report["files"] for s in f.get("symbols", [])}
    assert {k: v["change"] for k, v in symbols.items()} == {
        "target": "body",
        "update": "signature",
        "obsolete": "deleted",
        "fresh": "added",
        "removed": "deleted",
        "moved": "moved",
    }
    assert "h" not in symbols["removed"]
    assert any(f.get("gap") and f["after"] == "notes.md" for f in report["files"])
    paths = symbols["target"]["tests"]
    assert [(t["via"][0][0], [e[1] for e in t["via"]]) for t in paths["candidates"]] == [
        ("test_direct", [3]),
        ("test_nested", [4, 2]),
    ], paths
    assert [t[0] for t in paths["unverified"]] == ["test_possible"]
    assert report["groups"][paths["unverified"][0][2]] == (
        "tests/test_possible.py",
        "unique-name",
        "medium",
        "invocation",
    )
    for test in paths["candidates"]:
        for _, _, group in test["via"]:
            path, resolution, _, use = report["groups"][group]
            assert path == "tests/test_unit.py" and resolution in {"exact", "scoped"}
            assert use == "invocation"
    projected = json.loads(change_impact.compact(report))
    assert ["old.py", "new.py"] in [row[0] for row in projected["files"]]
    assert [row[2] for row in projected["symbols"] if row[3] == "deleted"] == [
        "removed",
        "obsolete",
    ]
    for key, name, lines in (
        ("direct", "test_direct", [3]),
        ("indirect", "test_nested", [4, 2]),
        ("unverified", "test_possible", [1]),
    ):
        ((target, sites),) = projected[key]
        assert projected["symbols"][target][2] == "target"
        assert sites[0][0] == name and [site[1] for site in sites] == lines
        for _, _, group in sites:
            resolution = projected["groups"][group][1]
            assert (resolution == "unique-name") == (key == "unverified")
    module.write_text("def newer(): pass\n")
    stale: dict[str, Any] = impact(root, "HEAD", index)
    assert any(
        f.get("gap") == "stale or unindexed file" and f["after"] == "tests/test_unit.py"
        for f in stale["files"]
    )


def test_rank_coedited_calls_even_when_test_changes_are_omitted(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tests = root / "tests"
    monkeypatch.setattr(change_impact, "MAX_CHANGES", 1)
    monkeypatch.setattr(change_impact, "MAX_DIRECT", 1)
    monkeypatch.setattr(change_impact, "MAX_PATHS", 1)

    module = root / "unit.py"
    source = "LIMIT = 1\ndef target(): return 1\ndef helper(): return target()\n"
    module.write_text(source)
    (tests / "test_old.py").write_text("def test_old(): target()\n")
    (tests / "test_api.py").write_text("import unit\ndef test_api(): unit.target()\n")
    (root / "conflict.py").write_text("def conflicted(): pass\n")
    (root / "link.md").write_text("def old(): pass\n")
    _commit(root)

    # An unmerged index can have a working copy identical to HEAD.
    blob = _git(root, "rev-parse", "HEAD:conflict.py").strip()
    _git(root, "update-index", "--force-remove", "conflict.py")
    _git(root, "update-index", "--index-info", data=b"100644 " + blob + b" 2\tconflict.py\n")
    module.write_text(source.replace("1", "2"))
    (root / "link.md").unlink()
    (root / "link.md").symlink_to("unit.py")
    (tests / "test_api.py").write_text(
        "import unit\ndef test_api(): unit.target()\ndef test_new(): unit.target()\n"
    )
    (tests / "test_z.py").write_text(
        "from unit import helper\ndef test_both(): helper(); target()\n"
    )
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    report: dict[str, Any] = impact(root, "HEAD", index)
    first, *rest = report["files"]
    assert first["after"] == "unit.py" and first["omitted"] == 1
    assert any(f.get("gap") == "unmerged" and f["after"] == "conflict.py" for f in rest)
    assert any(f.get("gap") == "unsupported Git status T" for f in rest)
    assert any(f.get("omitted") and not f["symbols"] for f in rest)
    (target,) = first["symbols"]
    assert target["name"] == "target"
    paths = target["tests"]
    assert paths["direct_omitted"] == 1 and paths["omitted"] == 2
    assert paths["candidates"][0]["via"][0][0] == "test_new"
    assert paths["unverified_omitted"] == 1, paths
    assert paths["unverified"][0][0] == "test_both"
    assert report["groups"][paths["unverified"][0][2]][1] == "unique-name"


def test_review_shares_slots_across_production_files_before_tests(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(change_impact, "MAX_CHANGES", 3)
    (root / "readme.md").write_text("baseline")
    _commit(root)
    (root / "a.py").write_text("".join(f"def a{i}(): pass\n" for i in range(10)))
    (root / "z.py").write_text("def z(): pass\n")
    (root / "tests/test_z.py").write_text("from z import z\ndef test_z(): z()\n")
    index_workspace(root)
    report: dict[str, Any] = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True))
    a, z, tests = report["files"]
    assert [s["name"] for s in a["symbols"]] == ["a0", "a1"]
    assert a["omitted"] == 8 and not tests["symbols"] and tests["omitted"]
    assert not z["omitted"] and z["symbols"][0]["name"] == "z"
    assert z["symbols"][0]["tests"]["candidates"][0]["via"][0][0] == "test_z"


def test_compact_omits_whole_rows_and_rolls_back_groups(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = root / "module.py"
    module.write_text("def target(): return 1\ndef helper(): return target()\n")
    (root / "tests/test_helper.py").write_text(
        "from module import helper\ndef test_indirect(): helper()\n"
    )
    _commit(root)
    module.write_text(module.read_text().replace("1", "2"))
    index_workspace(root)
    report: dict[str, Any] = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True))
    (entry,) = report["files"]
    (symbol,) = entry["symbols"]
    assert len(symbol["tests"]["candidates"]) == 1
    monkeypatch.setattr(change_impact, "MAX_INDIRECT_TOKENS", 0)
    projected = json.loads(change_impact.compact(report))
    assert not projected["groups"] and not projected["indirect"]
    assert projected["walks"][0][3:] == [0, 0, 1]

    huge = "x" * 10000
    entry["symbols"].insert(0, {"name": huge})
    report["files"].insert(0, {"before": huge, "after": huge, "gap": "unsupported"})
    raw = change_impact.compact(report)
    projected = json.loads(raw)
    assert len(raw) <= 9600 and projected["coverage"]["files_omitted"] == 1
    assert projected["files"] == [["module.py", 1, [0, 0], None]]
    assert projected["symbols"][0][2] == "target"


def test_follow_only_unseen_witnesses_and_reject_same_shape_edit(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = root / "module.py"
    module.write_text("def target(): return 1\ndef helper(): return target()\n")
    (root / "tests/test_helper.py").write_text(
        "from module import helper\n"
        + "".join(f"def test_indirect_{i}_{'x' * 180}(): helper()\n" for i in range(60))
    )
    _commit(root)
    monkeypatch.setattr(change_impact, "MAX_PATHS", 1)

    def review() -> tuple[str, change_impact.Details]:
        index = SymbolIndex(db_file_path(root), read_only=True)
        details = change_impact.Details()
        report = impact(root, "HEAD", index, details)
        return change_impact.compact(report, details.snapshot), details

    module.write_text(module.read_text().replace("1", "2"))
    index_workspace(root)
    first, details = review()
    projected = json.loads(first)
    ((_, shown),) = projected["indirect"]
    assert projected["walks"][0][-1] == 59
    raw = change_impact.follow_up(first, details, projected["snapshot"], 0)
    answer = json.loads(raw)
    assert len(raw) <= 9600
    assert answer["source"] == {
        "before": {"start": 1, "lines": ["def target(): return 1"], "omitted": 0},
        "after": {"start": 1, "lines": ["def target(): return 2"], "omitted": 0},
    }
    assert len(answer["indirect"]) + answer["indirect_omitted"] == 59
    assert answer["indirect_omitted"] and answer["indirect"]
    assert len(answer["sites"]) == len(answer["indirect"]) + 1
    for ids in answer["indirect"]:
        caller, helper = (answer["sites"][i] for i in ids)
        assert caller[0] != shown[0][0]
        assert caller[2] == "tests/test_helper.py" and caller[-1] == "invocation"
        assert helper[:3] == ["helper", 2, "module.py"]
    for row in (-1, 1):
        assert json.loads(change_impact.follow_up(first, details, details.snapshot, row)) == {
            "rejected": "unknown symbol row"
        }

    module.write_text(module.read_text().replace("2", "3"))
    for refreshed in (False, True):
        if refreshed:
            index_workspace(root)
        newer, current = review()
        assert json.loads(change_impact.follow_up(newer, current, details.snapshot, 0)) == {
            "rejected": "stale snapshot"
        }
        if refreshed:
            assert json.loads(newer)["symbols"] == projected["symbols"]


def test_follow_added_deleted_oversized_and_ambiguous_source(root: Path) -> None:
    module = root / "module.py"
    module.write_text("def gone(): pass\n")
    _commit(root)
    module.write_text(
        "def large(): return '" + "x" * 10000 + "'\n"
        "def duplicate(): pass\ndef duplicate(): pass\n"
        "def added():\n" + "    pass\n" * 6
    )
    index_workspace(root)
    details = change_impact.Details()
    report = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True), details)
    first = change_impact.compact(report, details.snapshot)
    sources = {}
    for i, row in enumerate(json.loads(first)["symbols"]):
        raw = change_impact.follow_up(first, details, details.snapshot, i)
        assert len(raw) <= 9600
        sources[row[2]] = json.loads(raw)["source"]
    assert sources["gone"] == {"before": {"start": 1, "lines": ["def gone(): pass"], "omitted": 0}}
    assert sources["large"] == {"after": {"start": 1, "lines": [], "omitted": 1}}
    assert sources["duplicate"]["gap"]
    assert sources["added"]["after"]["omitted"] == 2


def test_review_targets_and_later_changed_line(root: Path) -> None:
    module = root / "module.py"
    original = b"def f():\r\n    a()\r\n    b()\r\n    c()\r\ndef g(): return 42"
    (root / ".gitattributes").write_text("module.py -text\n")
    module.write_bytes(original)
    _commit(root)
    module.write_bytes(
        original.replace(b"a()", b"d()").replace(b"c()", "c('ü')".encode()).replace(b"42", b"43")
    )
    index_workspace(root)
    details = change_impact.Details()
    report = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True), details)
    first = change_impact.compact(report, details.snapshot)

    def request(*selectors: str) -> dict[str, Any]:
        raw = change_impact.review(first, details, details.snapshot, list(selectors))
        assert len(raw) <= 9600
        return dict(json.loads(raw))

    f, g = request("0", "1")["rows"]
    assert f["source"]["before"]["lines"] == [[2, "    a()\r\n"], [4, "    c()\r\n"]]
    assert g["source"]["after"]["lines"] == [[5, "def g(): return 43"]]
    (later,) = request("0:after:4")["rows"]
    assert later["source"] == {
        "after": dict(lines=[[4, "    c('ü')\r\n"]], skipped=1, remaining=0, next=None)
    }
    assert "indirect" not in later
    for args in (
        [],
        ["0", "0"],
        ["-1"],
        ["2"],
        ["0:after:3"],
        ["0:after:5"],
        ["0:bogus:4"],
        ["0:after:x"],
        ["0"] * 9,
    ):
        assert request(*args)["rejected"]
    assert "stale snapshot" in change_impact.review(first, details, "stale", ["0"])


def test_review_continuation_budget_and_missing_source(root: Path) -> None:
    module = root / "module.py"
    module.write_text("")
    _commit(root)
    module.write_text(
        "def f():\n" + "    run('" + "x" * 10000 + "')\n"
        "def g():\n" + ("    run('" + "💬" * 100 + "')\n") * 20 + "def h(): pass\ndef h(): pass\n"
    )
    index_workspace(root)
    details = change_impact.Details()
    report = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True), details)
    first = change_impact.compact(report, details.snapshot)

    def request(*selectors: str) -> list[dict[str, Any]]:
        raw = change_impact.review(first, details, details.snapshot, list(selectors))
        assert len(raw) <= 9600
        return list(json.loads(raw)["rows"])

    f, g, h = request("0", "1", "2")
    assert h["source"]["gap"]
    assert f["source"]["after"]["next"] == 2
    assert request("0:after:2")[0]["source"]["after"]["gap"]
    page = g["source"]["after"]
    assert page["lines"] and page["remaining"]
    lines = []
    while True:
        lines.extend(page["lines"])
        if not page["remaining"]:
            break
        page = request(f"1:after:{page['next']}")[0]["source"]["after"]
        assert page["lines"] and page["skipped"] == len(lines)
    assert [number for number, text in lines] == list(range(3, 24))


@pytest.mark.parametrize("lose_at", [None, 0, 1])
def test_review_resumes_shared_paths_across_rows_and_rejects_stale_cursor(
    root: Path, monkeypatch: pytest.MonkeyPatch, lose_at: int | None
) -> None:
    module = root / "module.py"
    module.write_text("def f(): return 1\ndef g(): return 2\ndef helper(): return f() + g()\n")
    (root / "tests/test_helper.py").write_text(
        "from module import helper\n"
        + "".join(f"def test_indirect_{i}_{'x' * 400}(): helper()\n" for i in range(60))
    )
    _commit(root)
    monkeypatch.setattr(change_impact, "MAX_PATHS", 1)
    module.write_text(module.read_text().replace("1", "3").replace("2", "4"))
    index_workspace(root)
    details = change_impact.Details()
    report = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True), details)
    first = change_impact.compact(report, details.snapshot)
    projected = json.loads(first)

    def request(*selectors: str, recover: bool = False) -> dict[str, Any]:
        raw = change_impact.review(
            first, details, details.snapshot, list(selectors), local_tables=recover
        )
        assert len(raw) <= 9600
        return dict(json.loads(raw))

    groups = projected["groups"]
    sites: list[list[Any]] = []
    calls: dict[int, list[str]] = {0: [], 1: []}
    for target, path in projected["indirect"]:
        calls[target].append(path[0][0])
        for site in path:
            if site not in sites:
                sites.append(site)
    assert all(len(names) == 1 for names in calls.values())
    page = request("1", "0", recover=lose_at == 0)
    cursor = page["next_paths"]
    mode, suffix = cursor.split(":", 1)
    assert request(("paths:" if mode == "local" else "local:") + suffix)["rejected"]
    assert request(cursor, "0")["rejected"]
    assert request(cursor.replace("1,0", "0,1"))["rejected"]
    assert request(cursor[:-1])["rejected"]
    assert "stale snapshot" in change_impact.review(first, details, "stale", [cursor])
    pages = 0
    while True:
        local = lose_at is not None and pages >= lose_at
        assert page.get("local_tables", False) is local
        if local:
            sites = []
            groups = []
        assert page["site_start"] == len(sites) and page["group_start"] == len(groups)
        for group in page["groups"]:
            assert group not in groups
            groups.append(group)
        for site in page["sites"]:
            assert site not in sites
            sites.append(site)
        assert any(row["indirect"] for row in page["rows"])
        for row in page["rows"]:
            assert ("source" in row) == (pages == 0)
            target = row["symbol"]
            for caller, helper in row["indirect"]:
                assert sites[helper][:2] == ["helper", 3]
                assert groups[sites[caller][2]][0] == "tests/test_helper.py"
                calls[target].append(sites[caller][0])
            assert len(calls[target]) + row["indirect_omitted"] == 60
        pages += 1
        if not page.get("next_paths"):
            break
        assert pages < 10
        page = request(page["next_paths"], recover=lose_at == pages)
    assert pages >= 3
    if lose_at is None:
        assert len(sites) == 61
    assert len(set(calls[0])) == 60 and calls[0] == calls[1]
    # The compact reply and counts alone cannot detect reordered hidden evidence.
    for paths in details.indirect.values():
        paths.reverse()
    assert request(cursor)["rejected"]


def test_review_reports_oversized_path_without_repeating_cursor(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = root / "module.py"
    module.write_text("def target(): return 1\ndef helper(): return target()\n")
    (root / "tests/test_helper.py").write_text(
        f"from module import helper\ndef test_{'x' * 10000}(): helper()\n"
    )
    _commit(root)
    monkeypatch.setattr(change_impact, "MAX_PATHS", 0)
    module.write_text(module.read_text().replace("1", "2"))
    index_workspace(root)
    details = change_impact.Details()
    report = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True), details)
    first = change_impact.compact(report, details.snapshot)
    page = json.loads(change_impact.review(first, details, details.snapshot, ["0"]))
    assert not page["sites"] and not page["groups"]
    raw = change_impact.review(first, details, details.snapshot, [page["next_paths"]])
    assert len(raw) <= 9600
    gap = json.loads(raw)
    assert gap["path_gap"] and "next_paths" not in gap
    assert gap["rows"][0]["indirect_omitted"] == 1
    assert not gap["sites"] and not gap["groups"]


def test_batched_hunks_align_repeated_headers_and_keep_line_endings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = b"def idle():\n    try:\n        check()\n    except Error:\n        fallback()\n"
    new = (
        b"def last():\n    try:\n        last()\n    except Error:\n        return None\n"
        b"\n\ndef idle():\n    return last()\n"
    )
    pairs = {
        10: (old, new),
        2: (old, old[:-1]),
        13: (b"a\r\nb\n", b"a\nb\n"),
        4: (b"a\rb\n", b""),
        5: (b"", b"a\nb"),
        6: (old, old),
        7: (b"a\n", b"diff --git a/old/2 b/new/2\n@@ -3 +1 @@\n"),
    }
    run = review_git.Git.run
    commands = 0

    def counted(self: review_git.Git, root: Path, *args: str, **kwargs: Any) -> bytes:
        nonlocal commands
        commands += 1
        assert sorted(p.name for p in (root / "old").iterdir()) == ["10", "13", "2", "7"]
        return run(self, root, *args, **kwargs)

    monkeypatch.setattr(review_git.Git, "run", counted)
    patches = review_git.Git().hunks(pairs)
    lines = {}
    for key, patch in patches.items():
        assert isinstance(patch, bytes)
        lines[key] = tuple(
            {i for i, marker in enumerate(side) if marker}
            for side in change_impact._changed_lines(*pairs[key], patch)
        )
    assert commands == 1
    assert lines == {
        10: ({1, 3, 5}, {1, 3, 5, 6, 7, 8, 9}),
        2: ({5}, {5}),
        13: ({1}, {1}),
        4: ({1}, set()),
        5: (set(), {1, 2}),
        6: (set(), set()),
        7: ({1}, {1, 2}),
    }


def test_dense_source_resumes_at_last_changed_line(root: Path) -> None:
    target = root / "dense.py"
    start = b'def dense():\n    return """\n'
    end = b'"""'
    count = 65536
    target.write_bytes(start + b"a\n" * count + end)
    _commit(root)
    target.write_bytes(start + b"b\n" * count + end)
    index_workspace(root)
    details = change_impact.Details()
    report = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True), details)
    first = change_impact.compact(report, details.snapshot)
    sources = details.sources["dense.py", "function", "dense"]
    for lines, changed in sources.values():
        assert changed == range(3, count + 3)
        assert len(lines.starts) == 1
    raw = change_impact.review(first, details, details.snapshot, [f"0:after:{count + 2}"])
    page = json.loads(raw)["rows"][0]["source"]["after"]
    assert page == dict(lines=[[count + 2, "b\n"]], skipped=count - 1, remaining=0, next=None)
    assert len(sources["before"][0].starts) == 1


def test_lazy_lines_only_split_on_lf() -> None:
    source = change_impact.Lines(b"a\rb\r\n\nlast")
    assert source[2] == b"last"
    assert source[0] == b"a\rb\r\n"
    assert source[1] == b"\n"
    with pytest.raises(IndexError):
        source[3]


def test_hunks_keep_only_coordinates_and_reject_shared_exhaustion() -> None:
    pairs = {0: (b"a\n" * 2048, b"b\n" * 2048)}
    assert review_git.Git().hunks(pairs) == {0: b"@@ -1,2048 +1,2048 @@\n"}
    with pytest.raises(ValueError, match="output limit"):
        review_git.Git(remaining=2048).hunks(pairs)
    with pytest.raises(ValueError, match="timed out"):
        review_git.Git(deadline=0).hunks(pairs)


def test_hunks_isolate_oversized_patch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(review_git, "MAX_OUTPUT", 1024)
    patches = review_git.Git().hunks({0: (b"a", b"b" * 1024), 1: (b"a", b"b")})
    assert patches[0] == "Git output limit exceeded"
    assert isinstance(patches[1], bytes) and b"@@ -1 +1 @@" in patches[1]


@pytest.mark.parametrize(
    "extra",
    [b"", b"a/old/1 b/new/1", b"a/old/2 b/new/1", b"a/old/3 b/new/3", b"malformed"],
)
def test_hunks_reject_incomplete_or_misaddressed_batches(
    monkeypatch: pytest.MonkeyPatch, extra: bytes
) -> None:
    def bad_patch(self: review_git.Git, root: Path, *args: str, **kwargs: Any) -> bytes:
        first = b"diff --git a/old/1 b/new/1\n@@ -1 +1 @@\n-a\n+b\n"
        return first + (b"diff --git " + extra + b"\n" if extra else b"")

    monkeypatch.setattr(review_git.Git, "run", bad_patch)
    patches = review_git.Git().hunks({1: (b"a", b"b"), 2: (b"a", b"c")})
    assert len(patches) == 2
    assert all(isinstance(patch, str) and "Git patch" in patch for patch in patches.values())


@pytest.mark.parametrize("header", [b"", b"@@ malformed", b"@@ -1,9000000 +1 @@", b"@@ -1 +0 @@"])
def test_hunks_reject_bad_coordinates(header: bytes) -> None:
    with pytest.raises(ValueError, match="hunk"):
        change_impact._changed_lines(b"a", b"b", header)


def test_hunk_failure_is_a_file_gap(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = root / "main.py"
    source.write_text("def f(): pass\n")
    _commit(root)
    source.write_text("def f(): return None\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    run = review_git.Git.run

    def fail_diff(self: review_git.Git, root: Path, *args: str, **kwargs: Any) -> bytes:
        if "--no-index" in args:
            raise ValueError("Git hunk comparison failed (exit 2)")
        return run(self, root, *args, **kwargs)

    monkeypatch.setattr(review_git.Git, "run", fail_diff)
    report: dict[str, Any] = impact(root, "HEAD", index)
    assert report["files"] == [
        dict(before="main.py", after="main.py", gap="Git hunk comparison failed (exit 2)")
    ]


def test_recover_declarations_across_files_and_reject_invalid_cursors(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(change_impact, "MAX_CHANGES", 2)
    (root / "seed.py").write_text("def unchanged(): pass\n")
    _commit(root)
    for name in ("a", "b"):
        (root / f"{name}.py").write_text(
            "".join(f"def {name}{i}(): return {i}\n" for i in range(4))
        )
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)

    def open_page(page: str | None = None) -> tuple[str, change_impact.Details]:
        details = change_impact.Details()
        result = impact(root, "HEAD", index, details, page=page)
        raw = change_impact.compact(result, details.snapshot)
        assert len(raw) <= 9600
        return raw, details

    first, initial = open_page()
    data = json.loads(first)
    assert [s[2] for s in data["symbols"]] == ["a0", "b0"]
    a, b = data["next_symbols"].values()
    for invalid in ("", "garbage", a + "," + a, a.replace(":1:", ":2:")):
        with pytest.raises(ValueError, match="symbol cursor"):
            open_page(invalid)
    second, current = open_page(f"{a},{b}")
    data = json.loads(second)
    assert [s[2] for s in data["symbols"]] == ["a1", "b1"]
    assert current.snapshot != initial.snapshot
    assert "rejected" in json.loads(change_impact.review(second, current, initial.snapshot, ["0"]))
    rows = json.loads(change_impact.review(second, current, current.snapshot, ["1"]))["rows"]
    assert rows[0]["source"]["after"]["lines"] == [[2, "def b1(): return 1\n"]]
    third, _ = open_page(data["next_symbols"]["1"])
    data = json.loads(third)
    assert [s[2] for s in data["symbols"]] == ["b2", "b3"]
    assert data["coverage"]["skipped"] == [2] and data["coverage"]["files_omitted"] == 1
    assert "next_symbols" not in data and not data["files"][0][1]
    (root / "a.py").write_text((root / "a.py").read_text().replace("return 3", "return 4"))
    index_workspace(root)
    with pytest.raises(ValueError, match="stale"):
        open_page(b)


def test_symbol_pages_resume_wire_omissions_and_stop_on_oversized_row(root: Path) -> None:
    (root / "seed.py").write_text("def unchanged(): pass\n")
    _commit(root)
    source = root / "new.py"
    names = [f"f{i:02d}_{'x' * 700}" for i in range(40)]
    source.write_text("".join(f"def {name}(): pass\n" for name in names))
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)

    def project(page: str | None = None) -> dict[str, Any]:
        details = change_impact.Details()
        report = impact(root, "HEAD", index, details, page=page)
        raw = change_impact.compact(report, details.snapshot)
        assert len(raw) <= 9600
        data: dict[str, Any] = json.loads(raw)
        return data

    shown: list[str] = []
    data = project()
    assert 0 < len(data["symbols"]) < 32
    while True:
        assert data["symbols"]
        shown.extend(s[2] for s in data["symbols"])
        assert data["files"][0][1] == len(names) - len(shown)
        if "next_symbols" not in data:
            break
        data = project(data["next_symbols"]["0"])
    assert shown == names
    source.write_text(f"def a{'x' * 10000}(): pass\ndef z(): pass\n")
    index_workspace(root)
    data = project(project()["next_symbols"]["0"])
    assert data["symbol_gap"] == "budget" and "next_symbols" not in data
    assert data["files"][0][1] == 2


def test_factory_hints_keep_ambiguous_dispatch_out_of_calls(root: Path) -> None:
    service = root / "pkg" / "service.py"
    service.parent.mkdir()
    service.write_text(
        "class Cache:\n"
        "    def get(self): return None\n"
        "@dataclass\n"
        "class Store:\n"
        "    def get(self): return None\n"
        "def make(flag):\n"
        "    if flag: return Cache()\n"
        "    return Store()\n"
    )
    _commit(root)
    service.write_text(
        service.read_text().replace("return None", "return load()", 1) + "def load(): return 1\n"
    )
    tests = root / "tests" / "test_get.py"
    tests.write_text(
        "from pkg import service as api\n"
        "def test_read(flag):\n"
        "    client = api.make(flag)\n"
        "    assert client.get()\n"
        "    assert client.get()\n"
        "def test_store_only():\n"
        "    client = api.make(False)\n"
        "    assert client.get()\n"
        "def test_reassigned():\n"
        "    client = api.make(True)\n"
        "    client = other.make()\n"
        "    assert client.get()\n"
        "def test_shadow(api):\n"
        "    client = api.make(True)\n"
        "    assert client.get()\n"
        "def test_wrong_module():\n"
        "    client = other.make(True)\n"
        "    assert client.get()\n"
        "def test_reference():\n"
        "    client = api.make(True)\n"
        "    assert client.get\n"
        "def test_branch(flag):\n"
        "    client = api.make(True)\n"
        "    if flag: client = other.make()\n"
        "    assert client.get()\n"
        "def test_nested():\n"
        "    client = api.make(True)\n"
        "    def helper(): return client.get()\n"
    )
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    details = change_impact.Details(python_sources={})
    first = change_impact.compact(impact(root, "HEAD", index, details), details.snapshot)
    compact = json.loads(first)
    assert not compact["direct"] and not compact["indirect"]
    unavailable = change_impact.Details(snapshot=details.snapshot)
    assert json.loads(change_impact.factory_hints(first, unavailable, details.snapshot)) == {
        "rejected": "factory sources unavailable"
    }
    stale = change_impact.factory_hints(first, details, "stale")
    assert json.loads(stale) == {"rejected": "stale snapshot"}
    raw = change_impact.factory_hints(first, details, details.snapshot)
    assert estimate_tokens(raw) <= INSPECT_DEFAULT_TOKEN_BUDGET
    candidates = json.loads(raw)
    assert not candidates["coverage"]["exhaustive"]
    assert candidates["coverage"]["limits"] == []
    assert [(row["test"], row["line"]) for row in candidates["unverified"]] == [
        ("test_read", 4),
    ]
    for row in candidates["unverified"]:
        assert row["returns"] == [["Cache", 7], ["Store", 8]]
        assert row["factory"] == "make"
        assert row["method"] == "get"
        assert [(cls, compact["symbols"][i][2], via) for cls, i, via in row["targets"]] == [
            ("Cache", "Cache.get", None),
            ("Cache", "load", 2),
        ]


def test_factory_hints_cap_and_omit_whole_rows(root: Path) -> None:
    service = root / "pkg" / "data.py"
    service.parent.mkdir()
    service.write_text(
        "class Item:\n"
        "    def save(self): return None\n"
        "def make(): return Item()\n"
        "def unknown(flag):\n"
        "    if flag: return Item()\n"
        "    return other()\n"
        "def many(n):\n" + "".join(f"    if n == {i}: return Item()\n" for i in range(5))
    )
    _commit(root)
    service.write_text(service.read_text().replace("None", "True"))
    tests = root / "tests" / "test_save.py"
    tests.write_text(
        "from pkg import data\n"
        "def test_unknown():\n"
        "    item = data.unknown(True)\n"
        "    item.save()\n"
        "def test_many():\n"
        "    item = data.many(1)\n"
        "    item.save()\n"
        + "".join(
            f"def test_save_{i}():\n    item = data.make()\n    item.save()\n" for i in range(70)
        )
    )
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    details = change_impact.Details(python_sources={})
    first = change_impact.compact(impact(root, "HEAD", index, details), details.snapshot)
    raw = change_impact.factory_hints(first, details, details.snapshot)
    assert raw == change_impact.factory_hints(first, details, details.snapshot)
    assert estimate_tokens(raw) <= INSPECT_DEFAULT_TOKEN_BUDGET
    page = json.loads(raw)
    assert page["coverage"]["limits"] == ["budget", "returns", "sites"]
    assert 0 < len(page["unverified"]) < page["coverage"]["max_sites"]
    for i, row in enumerate(page["unverified"]):
        assert row["test"] == f"test_save_{i}"
        assert row["targets"] == [["Item", 0, None]]


def _factory_probe(
    args: str = "True",
    *,
    declaration: str = "flag",
    guard: str = "flag",
    service_extra: str = "",
    module_extra: str = "",
    test_extra: str = "",
) -> list[dict[str, Any]]:
    service = (
        "class Cache:\n"
        "    def get(self): return load()\n"
        "class Store: pass\n"
        "def load(): return 42\n"
        f"def make({declaration}):\n"
        f"    if {guard}:\n"
        "        return Cache()\n"
        "    else:\n"
        "        return Store()\n" + service_extra
    )
    test = (
        "from pkg import service as api\n"
        f"{module_extra}\n"
        "def test_get(flag):\n"
        f"    item = api.make({args})\n"
        f"    {test_extra}\n"
        "    item.get()\n"
    )
    page = {
        "files": [["pkg/service.py"]],
        "symbols": [
            [0, "method", "Cache.get", "body", 2, 2, "one"],
            [0, "function", "load", "body", 4, 4, "two"],
        ],
    }
    sources = {"pkg/service.py": service.encode(), "tests/test_get.py": test.encode()}
    raw = factory_candidates(page, sources, "snapshot")
    result: list[dict[str, Any]] = json.loads(raw)["unverified"]
    return result


@pytest.mark.parametrize(
    ("declaration", "guard", "args"),
    [
        ("flag", "flag", "False"),
        ("flag", "not flag", "True"),
        ("*, flag", "flag", "flag=False"),
        ("flag=False", "flag", ""),
        ("*, flag=True", "not flag", ""),
        ("flag, /", "flag", "flag=True"),
        ("flag", "flag", "True, flag=False"),
        ("flag", "flag", "*args"),
        ("flag", "flag", "**kwargs"),
    ],
)
def test_factory_skips_other_branch_or_unsupported_call(
    declaration: str, guard: str, args: str
) -> None:
    assert not _factory_probe(args, declaration=declaration, guard=guard)


@pytest.mark.parametrize(
    ("declaration", "guard", "args"),
    [
        ("flag", "flag", "True"),
        ("flag", "not flag", "False"),
        ("*, flag", "flag", "flag=True"),
        ("flag=True, /", "flag", ""),
    ],
)
def test_factory_selects_one_literal_branch(declaration: str, guard: str, args: str) -> None:
    (lead,) = _factory_probe(args, declaration=declaration, guard=guard)
    assert lead["returns"] == [["Cache", 7]]
    assert lead["targets"] == [["Cache", 0, None], ["Cache", 1, 2]]


def test_factory_keeps_unknown_guard_and_drops_rebound_helper() -> None:
    (lead,) = _factory_probe(guard="flag and enabled()", service_extra="load = other\n")
    assert lead["returns"] == [["Cache", 7], ["Store", 9]]
    assert lead["targets"] == [["Cache", 0, None]]


@pytest.mark.parametrize(
    "extra",
    [
        {"module_extra": "from other import service as api"},
        {"module_extra": "import other as api"},
        {"module_extra": "api = other"},
        {"module_extra": "from other import *"},
        {"module_extra": "api.make = other"},
        {"service_extra": "make = other"},
        {"service_extra": "Cache = other"},
        {"service_extra": "Cache.get = other"},
        {"test_extra": "import other as item"},
        {"test_extra": "def item(): pass"},
        {"test_extra": "item.get = other"},
        {"test_extra": "match flag:\n        case item: pass"},
        {"test_extra": "try: pass\n    except Exception as item: pass"},
    ],
)
def test_factory_skips_rebound_names(extra: dict[str, str]) -> None:
    assert not _factory_probe(**extra)


def test_factory_collision_includes_changed_file_with_no_visible_rows() -> None:
    page = {
        "files": [["src/pkg/service.py"]],
        "symbols": [[0, "method", "Item.get", "body", 2, 2, "one"]],
    }
    sources = {
        "src/pkg/service.py": (
            b"class Item:\n    def get(self): return 1\ndef make(): return Item()\n"
        ),
        "pkg/service/__init__.py": b"",
        "tests/test_get.py": (
            b"from pkg import service\ndef test_get():\n    a = service.make()\n    a.get()\n"
        ),
    }
    result = json.loads(factory_candidates(page, sources, "snapshot"))
    assert not result["unverified"]
    assert result["coverage"]["limits"] == ["module_collision"]


def test_review_rejects_clean_filter_before_git_diff(root: Path) -> None:
    target = root / "source.py"
    target.write_text("def f(): return 1\n")
    _commit(root)
    _git(root, "config", "filter.probe.clean", "touch invoked && cat")
    (root / ".gitattributes").write_text("*.py filter=probe\n")
    target.write_text("def f(): return 21\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    with pytest.raises(ValueError, match="Git filter on tracked path"):
        impact(root, "HEAD", index)
    assert not (root / "invoked").exists()


def test_explicit_text_crlf_matches_git_and_keeps_raw_source(root: Path) -> None:
    target = root / "source.py"
    (root / ".gitattributes").write_text("*.py text eol=crlf\n")
    target.write_bytes(b"def untouched(): return 7\ndef changed(): return 1\n")
    _commit(root)
    target.write_bytes(b"def untouched(): return 7\r\ndef changed(): return 2\r\n")
    assert b"@@ -2 +2 @@" in _git(root, "diff", "-U0", "HEAD", "--", "source.py")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    details = change_impact.Details()
    report: dict[str, Any] = impact(root, "HEAD", index, details)
    assert [row["name"] for row in report["files"][0]["symbols"]] == ["changed"]
    source = details.sources["source.py", "function", "changed"]
    assert list(source["before"][1]) == list(source["after"][1]) == [2]
    assert source["after"][0][1].endswith(b"\r\n")


def test_review_exposes_transform_gaps_in_compact_reply(root: Path) -> None:
    cases = {
        "binary.py": "-diff",
        "custom.py": "diff=custom",
        "id.py": "ident",
        "auto.py": "text=auto",
        "encoding.py": "working-tree-encoding=UTF-8",
    }
    (root / ".gitattributes").write_text("".join(f"{p} {attr}\n" for p, attr in cases.items()))
    for path in cases:
        (root / path).write_text("def f(): return 1\n")
    _commit(root)
    for path in cases:
        (root / path).write_bytes(b"def f(): return 21\r\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    page = json.loads(change_impact.compact(impact(root, "HEAD", index)))
    assert not page["symbols"]
    assert {row[0] for row in page["files"] if row[3]} == set(cases)
    assert review_git.comparison_bytes(b"a\r\n", {"text": "unset"}, "true") == b"a\r\n"
    with pytest.raises(ValueError, match="ambiguous"):
        review_git.comparison_bytes(b"a\r\n", {}, "input")


def test_review_rejects_mid_read_edit(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = root / "source.py"
    target.write_text("def f(): return 1\n")
    _commit(root)
    target.write_text("def f(): return 2\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    changed_lines = change_impact._changed_lines

    def change_file(old: bytes, new: bytes, patch: bytes) -> tuple[bytearray, bytearray]:
        target.write_text("def f(): return 3\n")
        return changed_lines(old, new, patch)

    monkeypatch.setattr(change_impact, "_changed_lines", change_file)
    with pytest.raises(ValueError, match="checkout changed"):
        impact(root, "HEAD", index)


def test_git_budget_rejects_partial_output(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="timed out"):
        review_git.Git(deadline=0).run(root, "--version")
    with pytest.raises(ValueError, match="Git rev-parse failed"):
        review_git.Git().run(root, "rev-parse", "--verify", "HEAD")
    git = review_git.Git(remaining=3)
    with pytest.raises(ValueError, match="output limit"):
        git.run(root, "--version")
    with pytest.raises(ValueError, match="output limit"):
        git.run(root, "--version")
    monkeypatch.setattr(review_git, "MAX_OUTPUT", 4)
    with pytest.raises(ValueError, match="output limit"):
        review_git.Git().run(root, "--version")


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("time.sleep(8)", "timed out"),
        ("os.close(1); time.sleep(8)", "timed out"),
        ("os.write(1, b'x' * 1000000); time.sleep(8)", "output limit"),
        (
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(8)'])",
            "timed out",
        ),
    ],
)
def test_git_reaps_stalled_processes(
    root: Path, monkeypatch: pytest.MonkeyPatch, code: str, reason: str
) -> None:
    popen = subprocess.Popen
    children = []

    def launch(args: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        script = "import os, subprocess, sys, time; os.write(1, b'partial'); " + code
        child = popen([sys.executable, "-c", script], **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(subprocess, "Popen", launch)
    start = time.monotonic()
    git = review_git.Git(deadline=start + 1, remaining=128)
    with pytest.raises(ValueError, match=reason):
        git.run(root, "--version")
    assert time.monotonic() - start < 5
    assert len(children) == 1 and children[0].returncode is not None


def test_bounded_pipe_reader_stops_on_first_overflow_byte() -> None:
    data = b"x" * (65536 * 3)
    with subprocess.Popen(
        [sys.executable, "-c", f"import sys; sys.stdout.buffer.write(b'x' * {len(data)})"],
        stdout=subprocess.PIPE,
        bufsize=0,
    ) as process:
        assert process.stdout is not None
        assert review_git._read_output(process.stdout, 65536, 5) == data[:65537]
        assert review_git._read_output(process.stdout, len(data) - 65537, 5) == data[65537:]
        assert process.wait(timeout=5) == 0


def test_file_cursor_replays_whole_omissions_and_symbol_offsets(root: Path) -> None:
    (root / "seed.py").write_text("def seed(): pass\n")
    _commit(root)
    for i in range(35):
        (root / f"mod{i:02}.py").write_text(f"def f{i:02}(): return 1\n")
    (root / "mod34.py").write_text("".join(f"def tail{j:02}(): pass\n" for j in range(34)))
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)

    def open_page(page: str | None = None) -> dict[str, Any]:
        details = change_impact.Details()
        result = impact(root, "HEAD", index, details, page=page)
        raw = change_impact.compact(result, details.snapshot)
        assert estimate_tokens(raw) <= INSPECT_DEFAULT_TOKEN_BUDGET
        data: dict[str, Any] = json.loads(raw)
        return data

    first = open_page()
    assert len(first["files"]) == 32 and first["coverage"]["files_omitted"] == 3
    cursor = first["next_files"]
    second = open_page(cursor)
    assert "next_files" not in second and second["coverage"]["files_skipped"] == 32
    assert [row[0][1] for row in first["files"] + second["files"]] == [
        f"mod{i:02}.py" for i in range(35)
    ]
    assert len({first["snapshot"], second["snapshot"]}) == 2
    tail = open_page(second["next_symbols"]["2"])
    assert "next_symbols" not in tail and "next_files" not in tail
    assert [s[2] for s in second["symbols"] + tail["symbols"] if s[2].startswith("tail")] == [
        f"tail{i:02}" for i in range(34)
    ]
    with pytest.raises(ValueError, match="invalid file cursor"):
        open_page(cursor.replace(":32:", ":31:"))
    (root / "mod33.py").write_text("def f33(): return 2\n")
    with pytest.raises(ValueError, match="stale"):
        open_page(cursor)


@pytest.mark.parametrize("event", ["untracked", "deleted", "attributes", "omitted", "staged"])
def test_snapshot_rejects_checkout_changes_beyond_visible_file(
    root: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    monkeypatch.setattr(change_impact, "MAX_FILES", 1)
    first, other, removed = (root / name for name in ("a.py", "b.py", "c.py"))
    for source in (first, other, removed):
        source.write_text("def f(): return 0\n")
    _commit(root)
    first.write_text("def f(): return 1\n")
    other.write_text("def f(): return 2\n")
    removed.unlink()
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    changed_lines = change_impact._changed_lines

    def change_file(old: bytes, new: bytes, patch: bytes) -> tuple[bytearray, bytearray]:
        if event == "untracked":
            (root / "new.py").write_text("def fresh(): pass\n")
        elif event == "deleted":
            removed.write_text("def f(): return 0\n")
        elif event == "attributes":
            (root / ".git/info/attributes").write_text("b.py -diff\n")
        elif event == "staged":
            _git(root, "add", "b.py")
        else:
            other.write_text("def f(): return 3\n")
        return changed_lines(old, new, patch)

    monkeypatch.setattr(change_impact, "_changed_lines", change_file)
    with pytest.raises(ValueError, match="checkout changed"):
        impact(root, "HEAD", index)


@pytest.mark.parametrize("edited", ["a.py", "c.py"])
def test_snapshot_rejects_sustained_edits_during_batch(
    root: Path, monkeypatch: pytest.MonkeyPatch, edited: str
) -> None:
    monkeypatch.setattr(change_impact, "MAX_FILES", 2)
    files = [root / name for name in ("a.py", "b.py", "c.py")]
    for path in files:
        path.write_text("def f(): return 0\n")
    _commit(root)
    for path in files:
        path.write_text("def f(): return 1\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    start, ready, stop = Event(), Event(), Event()

    def edit() -> int:
        scratch = root.parent / "replacement"
        count = 0
        if start.wait(5):
            while not stop.is_set():
                scratch.write_text(f"def f(): return {2 + count % 2}\n")
                scratch.replace(root / edited)
                count += 1
                if count == 3:
                    ready.set()
                stop.wait(0.002)
        return count

    run = review_git.Git.run

    def during_batch(self: review_git.Git, cwd: Path, *args: str, **kwargs: Any) -> bytes:
        if "--no-index" in args:
            assert len(list((cwd / "old").iterdir())) == 2
            start.set()
            assert ready.wait(5)
        return run(self, cwd, *args, **kwargs)

    monkeypatch.setattr(review_git.Git, "run", during_batch)
    with ThreadPoolExecutor(max_workers=1) as pool:
        writes = pool.submit(edit)
        try:
            with pytest.raises(ValueError, match="checkout changed"):
                impact(root, "HEAD", index)
        finally:
            stop.set()
        assert writes.result() >= 3


def test_review_rejects_stale_test_outside_page(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(change_impact, "MAX_FILES", 1)
    source = root / "unit.py"
    source.write_text("def target(): return 1\n")
    test = root / "tests/test_get.py"
    test.write_text("import unit\ndef test_get(): unit.target()\n")
    _commit(root)
    source.write_text("def target(): return 2\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    current: dict[str, Any] = impact(root, "HEAD", index)
    assert current["groups"][0][0] == "tests/test_get.py"
    test.write_text("def test_get(): pass\n")
    with pytest.raises(ValueError, match="stale witness"):
        impact(root, "HEAD", index)


def test_batched_git_blobs_keep_exact_bytes_and_split_by_limit(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {"a\nx.py": b"\x00" * 200, "b.py": b"b" * 200, "same.py": b"b" * 200, "zero.py": b""}
    for path, data in files.items():
        (root / path).write_bytes(data)
    (root / "large.py").write_bytes(b"x" * 201)
    _commit(root)
    monkeypatch.setattr(review_git, "MAX_OUTPUT", 300)
    assert review_git.Git().blobs(root, "HEAD", [*files, "large.py"], 200) == files


@pytest.mark.parametrize("bad", [b"", b"bad", b"extraneous"])
def test_batched_git_blobs_reject_invalid_framing(
    root: Path, monkeypatch: pytest.MonkeyPatch, bad: bytes
) -> None:
    header = b"1" * 40 + b" blob 4\n"

    def run(self: review_git.Git, root: Path, *args: str, **kwargs: Any) -> bytes:
        if "--batch-check" in args:
            return header
        if bad == b"extraneous":
            return header + b"data\n" + bad
        return header + bad + b"\n"

    monkeypatch.setattr(review_git.Git, "run", run)
    with pytest.raises(ValueError, match="Git batch"):
        review_git.Git().blobs(root, "HEAD", ["a.py"], 4)


def test_git_review_limits_reject_oversized_manifest_and_non_posix(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(change_impact, "MAX_DELTAS", 1)
    (root / "a.py").write_text("def a(): pass\n")
    _commit(root)
    (root / "b.py").write_text("def b(): pass\n")
    (root / "c.py").write_text("def c(): pass\n")
    with pytest.raises(ValueError, match="change limit"):
        change_impact._checkout(root, "HEAD", review_git.Git())
    monkeypatch.setattr(review_git, "os", SimpleNamespace(name="nt"))
    with pytest.raises(ValueError, match="requires POSIX"):
        review_git.Git().run(root, "--version")


def test_file_cursor_resumes_wire_budget_and_skips_one_oversized_path() -> None:
    paths = ["fold/" * 150 + str(i) for i in range(20)]

    def render(start: int, names: list[str]) -> dict[str, Any]:
        report = {
            "files": [dict(before=p, after=p, gap="unsupported") for p in names[start:]],
            "coverage": {"files_omitted": start},
            "symbol_state": "state",
            "file_start": start,
            "base": "base",
        }
        raw = change_impact.compact(report, "snapshot")
        assert estimate_tokens(raw) <= INSPECT_DEFAULT_TOKEN_BUDGET
        page: dict[str, Any] = json.loads(raw)
        return page

    first = render(0, paths)
    stop = len(first["files"])
    assert 0 < stop < len(paths)
    assert first["next_files"] == change_impact._file_cursor("state", stop)
    second = render(stop, paths)
    assert [row[0] for row in first["files"] + second["files"]] == paths
    assert "next_files" not in second
    oversized = render(0, ["x" * 10000, "ok.py"])
    assert oversized["file_gap"] == "budget" and not oversized["files"]
    assert oversized["next_files"] == change_impact._file_cursor("state", 1)
