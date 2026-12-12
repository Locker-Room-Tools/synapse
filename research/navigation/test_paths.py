import sqlite3
from contextlib import closing

from research.navigation.paths import graph, traverse


def test_only_structural_calls_with_sites_enter_paths() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE symbols(id, handle, name, file_path, language, start_line, end_line);
            INSERT INTO symbols VALUES
                (1, 'a', 'entry', 'src/a.py', 'python', 1, 10),
                (2, 'b', 'worker', 'src/a.py', 'python', 11, 20),
                (3, 'c', 'finish', 'src/a.py', 'python', 21, 30);
            CREATE TABLE relations(id, from_symbol_id, to_symbol_id, from_file_path, kind,
                                   start_line, usage_kind, resolution, confidence);
            INSERT INTO relations VALUES
                (1, 1, 3, 'src/a.py', 'references', 3, 'invocation', 'unique-name', 'medium'),
                (2, 1, 3, 'src/a.py', 'references', 4, 'declared-type', 'exact', 'high'),
                (3, 1, 3, 'src/a.py', 'references', 99, 'invocation', 'exact', 'high'),
                (4, 1, 2, 'src/a.py', 'references', 8, 'invocation', 'scoped', 'medium'),
                (5, 2, 3, 'src/a.py', 'references', 14, 'invocation', 'exact', 'high'),
                (6, 3, 2, 'src/a.py', 'references', 22, 'invocation', 'exact', 'high');
        """)
        edges = graph(db)
    paths, flags = traverse(edges, "a", 2, 3)
    assert flags == {"cycle"}
    assert [(hop.line, hop.resolution, hop.confidence) for hop in paths["c"]] == [
        (8, "scoped", "medium"),
        (14, "exact", "high"),
    ]
    for depth, nodes, expected in ((1, 3, "depth"), (2, 2, "nodes")):
        paths, flags = traverse(edges, "a", depth, nodes)
        assert set(paths) == {"a", "b"}
        assert flags == {expected}
