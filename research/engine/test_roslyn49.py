"""Compiled controls for the C# endpoint audit."""

import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from research.engine.roslyn49 import check, compare, predictions

pytestmark = pytest.mark.skipif(
    not shutil.which("dotnet")
    or not subprocess.check_output(["dotnet", "--version"]).startswith(b"11."),
    reason="Requires the .NET 11 SDK",
)


def test_physical_join_and_controls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "source"
    root.mkdir()
    caller = (
        "class Grid {\r\n"
        "    Identity Identity => null;\r\n"
        "    Identity Create() => new Identity();\r\n"
        "    void Run(System.Action f, I i) {\r\n"
        '#line 42 "elsewhere.cs"\r\n'
        '        var s = "💡"; A.Parse(1); A.Parse(s); i.Call(); f();\r\n'
        "        System.Console.WriteLine(nameof(Grid));\r\n"
        "#if OTHER\r\n"
        "        A.Hidden();\r\n"
        "#endif\r\n"
        "    }\r\n"
        "}\r\n"
    ).encode("utf-8-sig")
    target = (
        "class Identity { } interface I { void Call(); } "
        "class A { public static void Parse(int n) { } public static void Parse(string s) { } "
        "public static void Hidden() { } }"
    ).encode("utf-8-sig")
    (root / "Grid.cs").write_bytes(caller)
    (root / "A.cs").write_bytes(target)
    files, unkeyed = check(root, Path("."), [], [], None)
    assert not unkeyed.total()
    sites = files["Grid.cs"]
    assert Counter(s["kind"] for s in sites) == {
        "implicit": 1,
        "method": 2,
        "interface": 1,
        "delegate": 1,
        "external": 1,
        "nameof": 1,
    }
    construction, first, second = sites[:3]
    assert construction["types"] == [
        {"file": "A.cs", "offset": 3, "kind": "class", "name": "Identity"}
    ]
    assert first["line"] == second["line"] == 6
    assert first["col"] == caller.splitlines()[5].index(b"Parse") + 1
    assert second["col"] == caller.splitlines()[5].rindex(b"Parse") + 1
    assert first["caller"]["offset"] == caller.index(b"void Run")
    assert first["target"]["offset"] == target.index(b"public static")
    assert second["target"]["offset"] == target.index(b"public static void Parse(string")

    rows = predictions(root, files)
    baseline = list(compare(files, rows))
    assert baseline[3]["status"] == "call-hit"
    assert baseline[3]["scope"] == "cross"
    assert baseline[-1]["site"] == ("Grid.cs", 9, 11, "invocation")
    assert baseline[-1]["status"] == "call-extra"

    key = "Grid.cs", 6, first["col"], "invocation"
    rows[key] = dict(caller=first["caller"], target=first["target"], resolution="exact")
    # Inject a property collision even if a future indexer rejects it.
    rows["Grid.cs", 3, construction["col"], "object-creation"] = dict(
        caller=construction["caller"],
        target=dict(
            file="Grid.cs",
            offset=caller.index(b"Identity Identity"),
            kind="property",
            name="Identity",
        ),
        resolution="scoped",
    )
    joined = list(compare(files, rows))
    assert joined[0]["status"] == "call-target"
    assert joined[1]["status"] == "call-hit"
    rows[key]["target"] = second["target"]
    assert list(compare(files, rows))[1]["status"] == "call-target"
    rows[key]["target"] = first["target"]
    rows[key]["caller"] = dict(first["caller"], offset=first["caller"]["offset"] + 1)
    assert list(compare(files, rows))[1]["status"] == "call-owner"
    rows["Grid.cs", 6, first["col"] + 1, "invocation"] = rows.pop(key)
    shifted = list(compare(files, rows))
    assert shifted[1]["status"] == "missing"
    assert shifted[-1]["status"] == "call-extra"
    with pytest.raises(ValueError, match="Duplicate compiler site"):
        list(compare({"Grid.cs": [first, first]}, rows))


def test_compiler_errors_stop_audit(tmp_path: Path) -> None:
    (tmp_path / "Error.cs").write_text("class C { void M() => Missing(); }")
    with pytest.raises(subprocess.CalledProcessError):
        check(tmp_path, Path("."), [], [], None)


def test_reduced_extension_local_generic_and_constructor_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "source"
    root.mkdir()
    (root / "Library.cs").write_text("""
        namespace N {
            enum Flag { First, Last }
            static class Operations {
                public static bool Includes(this Flag f, Flag value) => f == value;
            }
            interface Handler<T> { void Run(); }
            interface Handler<T,U> { void Run(); }
            class Box {
                public Box(int size) {}
            }
            class Primary
                (int value) {
                public Primary(string other) : this(42) {}
            }
            class Choice {
                public Choice(int value) {}
                public Choice(string value) {}
            }
        }
        """)
    (root / "Use.cs").write_text("""
        namespace N {
            class C {
                void Run(Handler<int> h, Handler<int, string> g, Flag f) {
                    h.Run();
                    g.Run();
                    f.Includes(Flag.First);
                    Visit(1);
                    void Visit(int n) { if (n > 0) Visit(n-1); }
                    new Box(1);
                    new Choice(1);
                    new Primary("value");
                }
            }
        }
        """)
    files, _ = check(root, Path("."), [], [], None)
    joined = list(compare(files, predictions(root, files)))
    active = [row for row in joined if row["site"][0] == "Use.cs"]
    assert [(row["compiler"]["kind"], row["status"]) for row in active] == [
        ("interface", "call-hit"),
        ("interface", "call-hit"),
        ("extension", "call-hit"),
        ("function", "call-hit"),
        ("function", "call-hit"),
        ("constructor", "call-hit"),
        ("constructor", "call-type"),
        ("constructor", "call-type"),
    ]
    assert active[0]["index"]["target"]["offset"] != active[1]["index"]["target"]["offset"]


def test_shadowed_enum_argument_selects_an_imported_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "source"
    root.mkdir()
    (root / "Shadow.cs").write_text("""
        namespace M {
            static class Imported {
                public static void Includes(this N.Flag f, string x) {}
            }
        }
        namespace N {
            using M;
            enum Flag { First }
            class Holder { public string First; }
            static class Local {
                public static void Includes(this Flag f, Flag value) {}
            }
            class C { void Run(Flag f, Holder Flag) { f.Includes(Flag.First); } }
        }
        """)
    files, _ = check(root, Path("."), [], [], None)
    (site,) = compare(files, predictions(root, files))
    assert "M.Imported" in site["compiler"]["binding"]
    assert site["status"] == "ambiguous"
