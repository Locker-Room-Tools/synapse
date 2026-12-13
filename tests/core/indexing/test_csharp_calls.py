"""Invocation evidence must select a method on the actual receiver."""

from pathlib import Path

import pytest

from synapse.core.indexing import (
    build_reference_relations,
    build_resolution_facts,
    index_workspace,
    parse_source,
)
from synapse.core.models import ResolutionMethod
from synapse.core.watch.worker import WatchWorker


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
    assert [target for _, target, _ in calls] == [
        None,
        "Hub.Go",
        None,
        None,
        "Hub.C.Go",
        None,
        None,
    ]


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


def test_local_functions_bind_by_block_even_before_declaration(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        class C {
            void Walk() {}
            void Run() {
                { Walk<int>(); void Walk<T>() { Walk<T>(); } }
                Walk();
                { void Walk() {} Action<Action> callback = Walk => Walk(); }
            }
        }
        """,
    ) == [
        ("Walk", "C.Run.Walk", ResolutionMethod.SCOPED),
        ("Walk", "C.Run.Walk", ResolutionMethod.SCOPED),
        ("Walk", "C.Walk", ResolutionMethod.SCOPED),
        ("Walk", None, ResolutionMethod.AMBIGUOUS),
    ]


def test_conditional_local_is_only_a_shadow(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        class C {
            void Walk() {}
            void Run() {
#if FLAG
                void Walk() {}
#endif
                Walk();
            }
        }
        """,
    ) == [("Walk", None, ResolutionMethod.AMBIGUOUS)]


def test_reduced_extension_requires_receiver_and_uncontested_scope(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        namespace N {
            enum Flag { A, B }
            struct Data { public void Show() {} }
            class Other {}
            static class Extensions {
                public static bool Includes(this Flag flag, Flag mask) => true;
                public static void Show(this Data data) {}
                public static void Print(this Data data) {}
                public static void Hide(this Data data) {}
                public static void Skip(this Other data) {}
            }
            static class More {
                public static void Hide(this Data data) {}
            }
            class C { void Run(Flag f, Data d, Other o) {
                f.Includes(Flag.A); f.Includes(o); d.Show(); d.Print(); d.Hide();
                o.Skip(); unknown.Print();
            }}
        }
        namespace Elsewhere { class X { void Run(Data d) { d.Print(); } } }
        """,
    ) == [
        ("Includes", "N.Extensions.Includes", ResolutionMethod.SCOPED),
        ("Includes", None, ResolutionMethod.UNRESOLVED),
        ("Show", "N.Data.Show", ResolutionMethod.EXACT),
        ("Print", "N.Extensions.Print", ResolutionMethod.SCOPED),
        ("Hide", None, ResolutionMethod.AMBIGUOUS),
        ("Skip", None, ResolutionMethod.UNRESOLVED),
        ("Print", None, ResolutionMethod.UNRESOLVED),
        ("Print", None, ResolutionMethod.UNRESOLVED),
    ]


def test_generic_interface_receiver_rejects_wrong_owner_and_overloads(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        interface I<T> { void Run(); void Only(); void Over(); void Over(int x); }
        interface I<T,U> { void Run(); }
        class C { void Use(I<int, string> pair, I<int> one) {
            pair.Run(); one.Run(); pair.Only(); one.Over();
        }}
        """,
    ) == [
        ("Run", "I.Run", ResolutionMethod.EXACT),
        ("Run", "I.Run", ResolutionMethod.EXACT),
        ("Only", None, ResolutionMethod.UNRESOLVED),
        ("Over", None, ResolutionMethod.AMBIGUOUS),
    ]


@pytest.mark.parametrize("watch", [False, True])
@pytest.mark.parametrize("inferred", [False, True])
def test_signature_edits_revisit_dependent_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool, inferred: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    client = root / "Client.cs"
    client.write_text(
        "using N; using System.Collections.Generic; namespace Client {"
        " class C { void Run(char c, Flag f, IEnumerable<I<int>> items) {"
        " f.Print(); foreach (var obj in items) obj.Take(); new Box(); c.IsHex(); } } }"
        if inferred
        else "namespace N { class C { void Run(char c, Flag f, I<int> obj) {"
        " f.Print(); obj.Take(); new Box(); c.IsHex(); } } }"
    )
    library = root / "Library.cs"
    source = """namespace N {
        enum Flag { A }
        static class Extensions {
            public static void Print(this Flag value) {}
        }
        interface I<T> { void Take(); }
        interface I<T,U> { void Take(); }
        class Box {
            public Box() {}
        }
        static class Characters { public static bool IsHex(this char c) => true; }
    }"""
    library.write_text(source)
    index_workspace(root, force=True)
    worker = WatchWorker(root)

    def targets() -> list[tuple[str, str | None, int | None]]:
        with worker.index.read_session() as reads:
            return [
                tuple(row)
                for row in reads.connection.execute(
                    "SELECT r.to_name, s.kind, s.start_line FROM relations r "
                    "LEFT JOIN symbols s ON s.id=r.to_symbol_id WHERE r.file_id=? "
                    "AND r.usage_kind IN ('invocation','object-creation') "
                    "ORDER BY r.start_byte_col",
                    (client.name,),
                )
            ]

    baseline = [
        ("Print", "method", 4),
        ("Take", "method", 6),
        ("Box", "constructor", 9),
        ("IsHex", "method", 11),
    ]
    assert targets() == baseline
    changed = (
        source.replace("this Flag", "Flag")
        .replace("I<T>", "I<T,U,V>")
        .replace("Box()", "Box(int i)")
    )
    for text, expected in (
        (source.replace("this char", "this byte"), [*baseline[:3], ("IsHex", None, None)]),
        (source, baseline),
        (changed, [("Print", None, None), ("Take", None, None), ("Box", "class", 8), baseline[3]]),
        (source, baseline),
        (
            source
            + """
            namespace N {
                static class Other { public static void Print(this Flag value) {} }
                interface IEnumerable<T> {}
                static class More { public static bool IsHex(this object c) => true; }
            }""",
            [
                ("Print", None, None),
                ("Take", None if inferred else "method", None if inferred else 6),
                ("Box", "constructor", 9),
                ("IsHex", None, None),
            ],
        ),
        (source, baseline),
    ):
        library.write_text(text)
        if watch:
            worker.apply_batch(reindex_paths=[library.name], remove_paths=[])
        else:
            index_workspace(root)
        assert targets() == expected
        index_workspace(root, force=True)
        assert targets() == expected


def test_conditional_generic_arity_is_not_an_interface_proof(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        interface Handler<T> { void Run(); }
        interface Handler<T,U> { void Run(); }
        class C {
#if USE_ONE
            Handler<int> target;
#else
            Handler<int,string> target;
#endif
            void Work() { target.Run(); }
        }
        """,
    ) == [("Run", None, ResolutionMethod.AMBIGUOUS)]


def test_import_scope_does_not_escape_or_trust_conditional_extensions(tmp_path: Path) -> None:
    calls = _calls(
        tmp_path,
        """
        namespace Model {
            enum Flag { A }
            static class Extensions {
                public static void Print(this Flag value) {}
#if OPTIONAL
                public static void Hidden(this Flag value) {}
#endif
            }
        }
        namespace Client {
            using Model;
            class C { void Run(Flag f) { f.Print(); f.Hidden(); } }
        }
        namespace Elsewhere { class C { void Run(Flag f) { f.Print(); } } }
        """,
    )
    assert calls == [
        ("Print", "Model.Extensions.Print", ResolutionMethod.SCOPED),
        ("Hidden", None, ResolutionMethod.UNRESOLVED),
        ("Print", None, ResolutionMethod.UNRESOLVED),
    ]


@pytest.mark.parametrize(
    "directive", ["#if MAYBE\nusing Extras;\n#endif", "using static Extras.E;"]
)
def test_uncertain_import_does_not_prove_an_extension(tmp_path: Path, directive: str) -> None:
    assert _calls(
        tmp_path,
        directive
        + """
        namespace Model {
            enum Flag { A }
            class C { void Run(Flag f) { f.Print(); } }
        }
        namespace Extras {
            using Model;
            static class E { public static void Print(this Flag value) {} }
        }
        """,
    ) == [("Print", None, ResolutionMethod.UNRESOLVED)]


@pytest.mark.parametrize(
    "shadow",
    [
        "class IEnumerable<T> {}",
        "using IEnumerable = Custom;",
        "using var = Other;",
        "class var {}",
    ],
)
def test_foreach_rejects_shadowed_collections(tmp_path: Path, shadow: str) -> None:
    source = (
        "using System.Collections.Generic; "
        + shadow
        + """
        interface Handler { void Run(); }
        class C {
            void Work(IEnumerable<Handler> items) {
                foreach (var h in items) h.Run();
            }
        }
    """
    )
    assert _calls(tmp_path, source) == [("Run", None, ResolutionMethod.UNRESOLVED)]


def test_foreach_uses_only_visible_unconditional_collection_declarations(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        using System.Collections.Generic;
        interface Handler<T> { void Run(); }
        interface Handler<T,U> { void Run(); }
        class C {
            IEnumerable<Handler<int>> entries;
#if SELECT
            IEnumerable<Handler<int>> optional;
#endif
            void Work(object entries) {
                foreach (var item in entries) item.Run();
                foreach (var item in optional) item.Run();
            }
            void Other() {
                foreach (var item in entries) item.Run();
                item.Run();
            }
        }
        """,
    ) == [
        ("Run", None, ResolutionMethod.AMBIGUOUS),
        ("Run", None, ResolutionMethod.AMBIGUOUS),
        ("Run", "Handler.Run", ResolutionMethod.SCOPED),
        ("Run", None, ResolutionMethod.AMBIGUOUS),
    ]


def test_extension_namespace_can_differ_from_receiver_namespace(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        namespace Model {
            using Operations;
            enum Flag { First }
            class C { void Run(Flag f) { f.Print(); } }
        }
        namespace Operations {
            using Model;
            static class Extensions { public static void Print(this Flag value) {} }
        }
        """,
    ) == [("Print", "Operations.Extensions.Print", ResolutionMethod.SCOPED)]


def test_scalar_extensions_require_a_visible_matching_receiver(tmp_path: Path) -> None:
    calls = _calls(
        tmp_path,
        """
        namespace Library {
            static class Extensions {
                public static bool IsHex(this char value) => true;
                public static void Check(this short value) {}
                public static void Test(this bool value) {}
                private static void Secret(this char value) {}
            }
            class Lexer { char c; void Run() { c.IsHex(); } }
        }
        namespace Client {
            using Library;
            class C {
                char c;
                void Run(short n, bool flag) {
                    c.IsHex(); n.Check(); flag.Test(); c.Secret();
                    ((char)n).IsHex(); n.IsHex();
                }
                void Shadow(int c) { c.IsHex(); }
                void Escaped(int @c) { c.IsHex(); }
                void Unknown(char? c) { c.IsHex(); }
                void Elements(char[] c) { c.IsHex(); c[0].IsHex(); }
                void Inferred() { var c = 'x'; c.IsHex(); }
            }
        }
        namespace Elsewhere { class C { void Run(char c) { c.IsHex(); } } }
        """,
    )
    hit = ("IsHex", "Library.Extensions.IsHex", ResolutionMethod.SCOPED)
    miss = ("IsHex", None, ResolutionMethod.UNRESOLVED)
    assert calls == [
        hit,
        hit,
        ("Check", "Library.Extensions.Check", ResolutionMethod.SCOPED),
        ("Test", "Library.Extensions.Test", ResolutionMethod.SCOPED),
        ("Secret", None, ResolutionMethod.UNRESOLVED),
        hit,
        *([miss] * 8),
    ]


def test_scalar_extensions_reject_conditional_and_competing_evidence(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        using Main;
        using Other;
        namespace Main {
            static class Extensions {
                public static void Print(this char value) {}
                public static void Select(this char value) {}
                public static void First(this char value) {}
                public static void Second(this char value) {}
#if OPTIONAL
                public static void Hidden(this char value) {}
#endif
            }
        }
        namespace Other {
            static class More {
                public static void Print(this object value) {}
                public static void Select(this char value, int i = 1) {}
                public static void First(this System.Char value) {}
            }
        }
        class C {
#if OPTIONAL
            char field;
#endif
            void Work(char c) {
                c.Print(); c.Select(); c.First(); field.Second(); c.Hidden();
            }
        }
        """,
    ) == [
        ("Print", None, ResolutionMethod.AMBIGUOUS),
        ("Select", None, ResolutionMethod.AMBIGUOUS),
        ("First", None, ResolutionMethod.AMBIGUOUS),
        ("Second", None, ResolutionMethod.UNRESOLVED),
        ("Hidden", None, ResolutionMethod.UNRESOLVED),
    ]


@pytest.mark.parametrize("watch", [False, True])
def test_indexed_extension_rechecks_each_declaration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    client = root / "Use.cs"
    client.write_text(
        "namespace N; partial class C { void Run(int i) { var s = reader.Text;"
        " s[i++].Print(); s[i].Print(); } }"
    )
    field, prop = root / "Field.cs", root / "Reader.cs"
    declaration = "namespace N; partial class C { private readonly Reader reader; }"
    library = "namespace N; class Reader { public string Text { get; } }"
    field.write_text(declaration)
    prop.write_text(library)
    (root / "Extension.cs").write_text(
        "namespace N; static class Ext { public static void Print(this char value) {} }"
    )
    index_workspace(root, force=True)
    worker = WatchWorker(root)

    def verify(expected: str | None) -> None:
        with worker.index.read_session() as reads:
            assert [
                row[0]
                for row in reads.connection.execute(
                    "SELECT s.qualified_name FROM relations r "
                    "LEFT JOIN symbols s ON s.id=r.to_symbol_id WHERE r.file_id=? "
                    "AND r.usage_kind='invocation'",
                    (client.name,),
                )
            ] == [expected, expected]

    verify("N.Ext.Print")
    for path, source, changed in (
        (prop, library, library.replace("string", "Other")),
        (field, declaration, declaration.replace("Reader", "Another")),
        (prop, library, library + " class Other { class Reader {} }"),
        (field, declaration, declaration + " partial class C { private readonly Reader reader; }"),
        (
            prop,
            library,
            library.replace(
                "public string Text { get; }", "\n#if OPT\npublic string Text { get; }\n#endif\n"
            ),
        ),
    ):
        for text, expected in ((changed, None), (source, "N.Ext.Print")):
            path.write_text(text)
            if watch:
                worker.apply_batch(reindex_paths=[path.name], remove_paths=[])
            else:
                index_workspace(root)
            verify(expected)
            index_workspace(root, force=True)
            verify(expected)


@pytest.mark.parametrize(
    ("other", "arguments"),
    [
        ("void Pick(int a, int b, int c = 0)", "1, 2"),
        ("void Pick(params int[] values)", "1, 2"),
        ("void Pick(int a, int b, params int[] values)", "1, 2"),
        ("void Pick<T>(T a, T b)", "1, 2"),
        ("void Pick(string a, string b)", "1, 2"),
        ("void Pick(int a)", "a: 1, b: 2"),
        ("void Pick(int a)", "ref x, 2"),
        ("void Pick(\nint a)", "1, 2"),
        ("void Pick(Dictionary<int, int> d)", "1, 2"),
        ("void Pick([Optional] int value)", "1, 2"),
    ],
)
def test_static_overload_requires_complete_fixed_counts(
    tmp_path: Path, other: str, arguments: str
) -> None:
    assert _calls(
        tmp_path,
        f"""
        static class Hub {{
            static void Pick(int a, int b) {{}}
            static {other} {{}}
            static void Run() {{ Pick({arguments}); }}
        }}
    """,
    ) == [("Pick", None, ResolutionMethod.AMBIGUOUS)]


def test_static_overload_requires_direct_caller_and_intact_arguments(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        static class Hub {
            static void Pick(int n) {}
            static void Pick() {}
            static void Run() {
                System.Action f = () => Pick(1);
                System.Action g = delegate { Pick(2); };
                Pick(3
#if EXTRA
                    + 4
#endif
                );
                Pick(5);
            }
        }
        """,
    ) == [
        ("Pick", None, ResolutionMethod.AMBIGUOUS),
        ("Pick", None, ResolutionMethod.AMBIGUOUS),
        ("Pick", None, ResolutionMethod.AMBIGUOUS),
        ("Pick", "Hub.Pick", ResolutionMethod.SCOPED),
    ]


def test_overload_rejects_inheritance_conditional_and_escaped_competitors(tmp_path: Path) -> None:
    assert _calls(
        tmp_path,
        """
        class Base { public static void Read(int n) {} }
        class Child : Base {
            static void Read(string s) {}
            static void Read() {}
            static void Run() { Read(1); }
        }
        static class Hub {
            static void Pick(int n) {}
            static void Pick() {}
            static void @Pick(string s) {}
            static void Save(int n) {}
#if OTHER
            static void Save() {}
#endif
            static void Test() { Pick("s"); Save(1); }
        }
    """,
    ) == [(name, None, ResolutionMethod.AMBIGUOUS) for name in ("Read", "Pick", "Save")]


@pytest.mark.parametrize("watch", [False, True])
def test_overload_and_sequence_extension_recheck_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    client = root / "Use.cs"
    client.write_text("""
        using System.Collections.Generic;
        using N;
        static partial class Hub {
            static void Run(INode node, List<Item> items, bool flag) {
                Pick(1, 2);
                node.Attach(items, flag);
            }
        }
    """)
    library = root / "Lib.cs"
    source = """using System.Collections.Generic;
        static partial class Hub {
            static void Pick(int a) {}
            [System.Obsolete]
            static void Pick(int a, int b) {}
        }
        namespace N {
            interface INode {}
            struct Item {}
            static class Extensions {
    public static void Attach<T>(this INode node, T items, bool flag) where T : IEnumerable<Item> {}
            }
        }"""
    library.write_text(source)
    index_workspace(root, force=True)
    worker = WatchWorker(root)

    def verify(expected: list[int | None]) -> None:
        with worker.index.read_session() as reads:
            assert [
                row[0]
                for row in reads.connection.execute(
                    "SELECT s.start_line FROM relations r "
                    "LEFT JOIN symbols s ON s.id=r.to_symbol_id "
                    "WHERE r.file_id=? AND r.usage_kind='invocation' ORDER BY r.start_line",
                    (client.name,),
                )
            ] == expected

    baseline: list[int | None] = [4, 11]
    verify(baseline)
    for old, new, expected in (
        ("Pick(int a)", "Pick(int a, int b = 0)", [None, 11]),
        ("Pick(int a)", "Pick(params int[] a)", [None, 11]),
        ("Pick(int a, int b)", "Pick(int a, int b, int c)", [None, 11]),
        ("static partial class", "partial class", [None, 11]),
        ("interface INode {}", "interface INode : IBase {}", [4, None]),
        ("public static", "private static", [4, None]),
        ("IEnumerable<Item>", "IEnumerable<Other>", [4, None]),
        ("bool flag", "int flag", [4, None]),
        ("struct Item", "class List<T> {} struct Item", [4, None]),
        ("struct Item", "class Other { void Attach() {} } struct Item", [4, None]),
    ):
        for text, targets in ((source.replace(old, new), expected), (source, baseline)):
            library.write_text(text)
            if watch:
                worker.apply_batch(reindex_paths=[library.name], remove_paths=[])
            else:
                index_workspace(root)
            verify(targets)
            index_workspace(root, force=True)
            verify(targets)


def test_enclosing_static_lookup_requires_direct_unshadowed_call(tmp_path: Path) -> None:
    calls = _calls(
        tmp_path,
        """
        using System;
        static partial class Hub {
            private static void Pick(int n) {}
            private static string ToString() => "";
            partial class Reader : IDisposable {
                string Show() => ToString();
                void Run() { Pick(1); this.Pick(1); Pick(n: 1); Pick<int>(1); }
                void Callback() { Action f = () => Pick(1); }
                void Shadow(Action<int> Pick) { Pick(1); }
            }
            partial class Child : Base { void Read() { Pick(1); } }
            partial class Escaped { Action<int> @Pick; void Read() { Pick(1); } }
        }
        class Base { protected void Pick(int x) {} }
        namespace Outer {
            static class Helpers { public static void Pick(int x) {} }
            partial class Reader { void Read() { Pick(1); } }
        }
        """,
    )
    assert [target for _, target, _ in calls] == [None, "Hub.Pick", *([None] * 8)]


@pytest.mark.parametrize("shadow", ["using IDisposable = Base;", "class IDisposable : Base {}"])
def test_disposal_name_must_not_hide_a_class(tmp_path: Path, shadow: str) -> None:
    assert _calls(
        tmp_path,
        f"""
        using System;
        {shadow}
        class Base {{ protected void Save() {{}} }}
        static partial class Hub {{
            static void Save() {{}}
            partial class Reader : IDisposable {{ void Run() {{ Save(); }} }}
        }}
        """,
    ) == [("Save", None, ResolutionMethod.AMBIGUOUS)]


@pytest.mark.parametrize("watch", [False, True])
def test_partial_calls_recheck_nearer_members_bases_and_signatures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "root"
    root.mkdir()
    client = root / "Use.cs"
    client.write_text("""
        using System;
        static partial class Hub {
            partial class Reader : IDisposable { void Run() { Pick(1); } }
        }
        partial class Report {
            void Run() {
                Write(Current, $"text");
                Write(Current, "text", true);
                Write(Current, "text", fatal: true);
                Write(Current, "text", flag);
            }
            void Shadow(Other Current) { Write(Current, "text"); }
        }
    """)
    library = root / "Lib.cs"
    source = """static partial class Hub {
        private static void Pick(int n) {}
        partial class Reader {}
    }
    struct Span {}
    struct Other {}
    partial class Report {
        public Span Current => default;
        private void Write(Span span, string text, bool fatal = false) {}
        private void Write(Other span, string text, bool fatal = false) {}
        private void Write(string text, bool fatal = false) {}
    }
    """
    library.write_text(source)
    index_workspace(root, force=True)
    worker = WatchWorker(root)

    def verify(pick: int | None, write: int | None) -> None:
        with worker.index.read_session() as reads:
            assert [
                row[0]
                for row in reads.connection.execute(
                    "SELECT s.start_line FROM relations r "
                    "LEFT JOIN symbols s ON s.id=r.to_symbol_id "
                    "WHERE r.file_id=? AND r.usage_kind='invocation' ORDER BY r.start_line",
                    (client.name,),
                )
            ] == [pick, write, write, None, None, None]

    verify(2, 9)
    for old, new, pick, write in (
        ("Reader {}", "Reader { void Pick(int n) {} }", 3, 9),
        ("Reader {}", "Reader { Action<int> @Pick; }", None, 9),
        ("Reader {}", "Reader : Base {}", None, 9),
        ("private static void", "private void", None, 9),
        ("Span Current", "Other Current", 2, 10),
        ("Span Current", "dynamic Current", 2, None),
        ("Write(Other span", "Write(Span span", 2, None),
        ("Write(string text", "Write<T>(string text", 2, None),
        ("class Report {", "class Report : Base {", 2, None),
    ):
        for text, a, b in ((source.replace(old, new), pick, write), (source, 2, 9)):
            library.write_text(text)
            if watch:
                worker.apply_batch(reindex_paths=[library.name], remove_paths=[])
            else:
                index_workspace(root)
            verify(a, b)
            index_workspace(root, force=True)
            verify(a, b)
