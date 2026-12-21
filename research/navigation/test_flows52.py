"""Compiler controls for the flow replay."""

from research.navigation.flows52 import Graph, matched_handles, tasks, verified


def test_orientation_wire_shapes() -> None:
    assert matched_handles('{"matches":[{"h":"a"}]}') == {"a"}
    assert matched_handles('{"match_fields":["n","h"],"matches":[["f","a"]]}') == {"a"}
    assert not matched_handles("{}")


def test_only_indirect_cross_file_pairs_and_every_hop_must_match() -> None:
    a, b, c, d = ("a.go", 0), ("a.go", 30), ("c.go", 0), ("d.go", 0)
    graph: Graph = {a: {b: {1}, d: {3}}, b: {c: {6, 8}}, c: {d: {2}, a: {3}}}
    pairs = tasks(graph)
    assert (a, c) in pairs and (a, d) not in pairs and (b, a) not in pairs
    assert tasks(graph, 1) == pairs[:1]
    ids = {"a": a, "b": b, "c": c}
    nodes = [{"h": h} for h in ids]
    hops = [{"file": "a.go", "line": 1}, {"file": "a.go", "line": 8}]
    assert verified(dict(nodes=nodes, hops=hops), graph, ids, (a, c))
    assert not verified(dict(nodes=nodes, hops=hops), graph, ids, (b, c))
    hops[1]["line"] = 7
    assert not verified(dict(nodes=nodes, hops=hops), graph, ids, (a, c))
