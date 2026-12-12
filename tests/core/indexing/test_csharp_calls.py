"""Invocation evidence must select a method on the actual receiver."""

from pathlib import Path

import pytest

from synapse.core.indexing import build_reference_relations, build_resolution_facts, parse_source
from synapse.core.models import ResolutionMethod


def _calls(root: Path, source: str) -> list[tuple[str, str | None, ResolutionMethod | None]]:
    parsed = parse_source(root / "Calls.cs", "csharp", source.encode(), workspace_root=root)
    symbols = {symbol.id: symbol for symbol in parsed.symbols}
    facts = build_resolution_facts(
        kinds={key: symbol.kind for key, symbol in symbols.items()},
        qualified_names={
            key: symbol.qualified_name or symbol.name for key, symbol in symbols.items()
        },
    )
    relations = build_reference_relations(
        parsed.references, {}, facts=facts, scope=parsed.scope, lookup=symbols.get
    )
    return [
        (r.to_name or "", facts.qualified_names.get(r.to_symbol_id or ""), r.resolution)
        for r in relations
        if r.usage_kind == "invocation"
    ]


@pytest.mark.parametrize("other", ["", "class Other { public void Sink() {} }"])
def test_direct_method_proof_is_independent_of_global_names(tmp_path: Path, other: str) -> None:
    assert (
        _calls(
            tmp_path, "class Hub { void Start() { Sink(); this.Sink(); } void Sink() {} }" + other
        )
        == [
            ("Sink", "Hub.Sink", ResolutionMethod.SCOPED),
        ]
        * 2
    )


def test_select_receiver_even_for_a_possible_recursive_call(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        class Parent { public virtual void Run() {} }
        class Hub : Parent {
            public override void Run() {
                base.Run();
                var peer = (Hub)value;
                peer.Run();
                ((Parent)value).Run();
                var other = new Other();
                other?.Run();
                Helpers.Run();
            }
        }
        class Other { public void Run() {} }
        static class Helpers { public static void Run() {} }
    """,
    ) == [
        ("Run", "Parent.Run", ResolutionMethod.SCOPED),
        ("Run", "Hub.Run", ResolutionMethod.EXACT),
        ("Run", "Parent.Run", ResolutionMethod.EXACT),
        ("Run", "Other.Run", ResolutionMethod.EXACT),
        ("Run", "Helpers.Run", ResolutionMethod.EXACT),
    ]


@pytest.mark.parametrize("receiver", ["unknown", "Regex", "base", "arr[0]", "arr", "other?.Next"])
def test_foreign_receiver_never_falls_back_to_wrapper_or_neighbor(
    tmp_path: Path, receiver: str
) -> None:
    calls = _calls(
        tmp_path,
        f"""
        class Wrapper {{
            void Escape(Wrapper[] arr) {{ {receiver}.Escape(); }}
            void Any() {{ {receiver}.Add(); }}
            void Add() {{}}
        }}
        class Unrelated {{ public void Add() {{}} }}
    """,
    )
    assert calls == [
        ("Escape", None, ResolutionMethod.UNRESOLVED),
        ("Add", None, ResolutionMethod.AMBIGUOUS),
    ]


def test_shadows_and_delegates_do_not_prove_method_calls(tmp_path: Path) -> None:
    calls = _calls(
        tmp_path,
        """
        class Hub {
            void Go() {}
            Action Field;
            void A(Action Go) { Go(); this.Go(); Field(); }
            void B() { Action Go = null; Go(); }
            void C() { void Go() {} Go(); }
            void D() { Action<Action> callback = Go => Go(); }
            void E() { var Hub = obj; Hub.Go(); }
        }
    """,
    )
    assert [name for name, _, _ in calls] == ["Go", "Go", "Field", "Go", "Go", "Go", "Go"]
    assert [target for _, target, _ in calls] == [None, "Hub.Go", None, None, None, None, None]


def test_generic_calls_are_not_generic_type_uses(tmp_path: Path) -> None:
    source = """
        class Hub {
            void Start(Hub h) { Go<int>(); this.Go<T>(); h?.Go<string>(); Go<int, int>(); }
            void Go<T>() {}
        }
    """
    assert _calls(tmp_path, source) == [
        ("Go", "Hub.Go", ResolutionMethod.SCOPED),
        ("Go", "Hub.Go", ResolutionMethod.SCOPED),
        ("Go", "Hub.Go", ResolutionMethod.EXACT),
        ("Go", None, ResolutionMethod.UNRESOLVED),
    ]


def test_arity_only_rejects_conflicts_and_never_selects_an_overload(tmp_path: Path) -> None:
    calls = _calls(
        tmp_path,
        """
        class Hub {
            void Run(Hub h) { Over(); h.Write(1); Foo(1); Bar(); }
            void Over() {}
            void Over(int n) {}
            void Write(int a, int b) {}
            void Foo(params int[] values) {}
            void Bar(int optional = 0) {}
        }
    """,
    )
    assert calls == [
        ("Over", None, ResolutionMethod.AMBIGUOUS),
        ("Write", None, ResolutionMethod.UNRESOLVED),
        ("Foo", "Hub.Foo", ResolutionMethod.SCOPED),
        ("Bar", "Hub.Bar", ResolutionMethod.SCOPED),
    ]


@pytest.mark.parametrize("kind", ["Leaf", "string"])
def test_override_with_inherited_overloads_requires_argument_evidence(
    tmp_path: Path, kind: str
) -> None:
    calls = _calls(
        tmp_path,
        """
        class Leaf {}
        class Root {
            public virtual void Walk(object other) {}
            public virtual void Walk(Target name) {}
        }
        class Child : Root {
            public override void Walk(Target name) {}
            void Run(object other, Target name, dynamic unknown) {
                Walk(other);
                this.Walk(name);
                Walk(unknown);
            }
        }
    """.replace("Target", kind),
    )
    ambiguous = ("Walk", None, ResolutionMethod.AMBIGUOUS)
    # Predefined types are opaque to the lexical binder.
    assert calls == [
        ambiguous,
        ("Walk", "Child.Walk", ResolutionMethod.SCOPED) if kind == "Leaf" else ambiguous,
        ambiguous,
    ]
