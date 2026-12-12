"""Scope extraction and per-name binding lookups."""

from dataclasses import replace
from pathlib import Path

from synapse.core.indexing import FileScope, TypeBinding, parse_source


def test_binding_lookup_preserves_frame_and_range_boundaries() -> None:
    outer = TypeBinding("x", "A", 0, 100, frame_end_byte=100)
    inner = TypeBinding("x", "B", 20, 40, frame_start_byte=20, frame_end_byte=40)
    parameter = TypeBinding("self", None, 0, 100, parameter=True)
    scope = FileScope(bindings=(outer, parameter, inner))
    assert scope.declared_type_at("x", 19) == outer
    assert scope.declared_type_at("x", 20) == inner
    assert scope.declared_type_at("x", 40) == inner
    assert scope.declared_type_at("x", 41) == outer
    assert scope.declared_type_at("x", 101) is None
    assert not scope.binds_name_at("X", 20)
    assert scope.binds_name_at("self", 40)
    assert not scope.rebinds_name_at("self", 40)

    # Rebinding inside the same frame can invalidate a proof outside the block.
    local = replace(inner, frame_start_byte=0, frame_end_byte=100)
    changed = replace(scope, bindings=(outer, local, replace(local, name="self")))
    assert changed.declared_type_at("x", 41) is None
    assert changed.rebinds_name_at("self", 40)
    assert not changed.binds_name_at("self", 41)
    assert scope.declared_type_at("x", 41) == outer
    assert not scope.rebinds_name_at("self", 40)


def test_same_range_conflicts_are_specific_to_the_spelling() -> None:
    x = TypeBinding("x", "A", 1, 8)
    y = TypeBinding("y", "B", 1, 8)
    scope = FileScope(bindings=(x, y, replace(x, type_name=None)))
    assert scope.binds_name_at("x", 1)
    assert scope.declared_type_at("x", 1) is None
    assert scope.declared_type_at("y", 8) == y
    assert scope.declared_type_at("absent", 1) is None


def test_python_scope_collects_nested_bindings_in_traversal_order(tmp_path: Path) -> None:
    source = b"""import helpers as helper
def run(x: A, value):
    z = C()
    def nested(value):
        return [v for v in value]
    return z
"""
    scope = parse_source(tmp_path / "lib.py", "python", source, tmp_path).scope
    assert [(b.name, b.type_name) for b in scope.bindings] == [
        ("helper", None),
        ("run", None),
        ("value", None),
        ("x", "A"),
        ("z", "C"),
        ("nested", None),
        ("value", None),
        ("v", None),
    ]
    assert scope.binds_name_at("v", source.index(b"for v"))
    assert not scope.binds_name_at("v", source.index(b"return z"))


def test_csharp_scope_keeps_aliases_and_multiple_declarators(tmp_path: Path) -> None:
    source = b"""using X = Outer.Services;
namespace N {
    class C {
        A Run(A x) {
            A first = x, second = first;
            if (first is B inner) { return inner; }
            return second;
        }
    }
}"""
    scope = parse_source(tmp_path / "Lib.cs", "csharp", source, tmp_path).scope
    assert scope.namespace_at(source.index(b"Run")) == "N"
    assert scope.aliases == (("X", "Outer.Services"),)
    assert [(b.name, b.type_name) for b in scope.bindings] == [
        ("x", "A"),
        ("first", "A"),
        ("second", "A"),
        ("inner", "B"),
    ]
