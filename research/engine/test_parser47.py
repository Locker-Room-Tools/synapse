"""Differential checks for the offline one-tree parser experiment."""

from pathlib import Path

import pytest
from tree_sitter import Parser, Tree

from research.engine.parser47 import MAX_BYTES, MAX_CHANGE, MAX_NODES, RecentTree
from synapse.core.indexing import hash_source
from synapse.core.languages import get_installed_language


def assert_same_tree(actual: Tree, expected: Tree) -> None:
    assert str(actual.root_node) == str(expected.root_node)
    pending = [(actual.root_node, expected.root_node)]
    while pending:
        left, right = pending.pop()
        assert left.type == right.type
        assert left.byte_range == right.byte_range
        assert left.start_point == right.start_point
        assert left.end_point == right.end_point
        pending.extend(zip(left.children, right.children, strict=True))


def test_multiline_edits_and_recovery() -> None:
    grammar = get_installed_language("python")
    cache = RecentTree()
    path = Path("example.py")
    prefix = "# café 🐍\r\n".encode() * 600
    suffix = b"# tail\r\n" * 800 + b"def tail(): pass"
    previous = None
    for body, hit in (
        ("def first(): pass", False),
        ("def café():\r\n    return '🍎'", True),
        ("", True),
        ("def broken(", False),
        ("def fixed(): pass", False),
        ("def fixed():\n    return 3", True),
    ):
        data = prefix + body.encode() + b"\r\n" + suffix
        digest = hash_source(data)
        tree = cache.parse(path, grammar, data, previous, digest)
        assert cache.hit is hit
        assert_same_tree(tree, Parser(grammar).parse(data))
        previous = digest


def test_path_grammar_and_external_write_misses() -> None:
    cache = RecentTree()
    previous = None
    for i, (name, language) in enumerate(
        (
            ("a.py", "python"),
            ("b.py", "python"),
            ("b.py", "javascript"),
            ("b.py", "javascript"),
        )
    ):
        data = f"x = {i}\n".encode()
        digest = hash_source(data)
        grammar = get_installed_language(language)
        tree = cache.parse(Path(name), grammar, data, previous, digest)
        assert not cache.hit
        assert_same_tree(tree, Parser(grammar).parse(data))
        previous = "external revision" if i == 2 else digest


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"#\xff", id="invalid-utf8"),
        pytest.param(b"#\x00", id="nul"),
        pytest.param(b"#" * (MAX_BYTES + 1), id="bytes"),
        pytest.param(b"x\n" * (MAX_NODES + 1), id="nodes"),
    ],
)
def test_unretained_input(data: bytes) -> None:
    cache = RecentTree()
    tree = cache.parse(
        Path("a.py"), get_installed_language("python"), data, None, hash_source(data)
    )
    assert tree.root_node.end_byte == len(data)
    assert cache.entry is None


def test_large_disjoint_changes_reparse() -> None:
    grammar = get_installed_language("python")
    cache = RecentTree()
    previous = None
    for name in (b"old", b"new"):
        data = name + b"\n#" + b" " * MAX_CHANGE + b"\n" + name
        digest = hash_source(data)
        tree = cache.parse(Path("a.py"), grammar, data, previous, digest)
        assert not cache.hit
        assert cache.entry is not None
        assert_same_tree(tree, Parser(grammar).parse(data))
        previous = digest
