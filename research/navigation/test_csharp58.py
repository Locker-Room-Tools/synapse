"""Cross-file and overload controls for the offline C# probe."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from research.navigation.csharp58 import candidates
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_file_path

CALLS = """namespace Example {
partial class Helper {
    int Right(int x) => Pick<int>(ref x);
    int Shadow(int x) {
        return Pick<int>(ref x);
        int Pick<T>(ref int value) => value + 1;
    }
    int Qualified(int x) => Other.
        Pick<int>(ref x);
    int Named(int x) => Pick<int>(value: ref x);
}
class Other {
    public static int Pick<T>(ref int value) => value + 2;
}
}
namespace Unrelated {
partial class Helper {
    int DifferentOwner(int x) => Example.Other.
        Pick<int>(ref x);
}
}
"""
HELPER = """namespace Example {
partial class Helper {
    private static int Pick<T>(ref int value) => value;
}
}
"""
OVERLOAD = """namespace Example {
partial class Helper {
    private static int Pick<T>(ref long value) => 0;
}
}
"""
PRINTER = """namespace Scriban.Syntax {
    public class ScriptNode {}
    public class Token : ScriptNode {}
}
namespace Scriban {
    using Scriban.Syntax;
    public class ScriptPrinter {
        public void Write(ScriptNode node) {}
        public void Write(string text) {}
    }
    public class Other {
        public void Write(string text) {}
    }
    public class TemplateContext {
        public void ToObject<T>(int a, int b) {}
        public void ToObject(int a, int b, int c) {}
    }
    public class Example {
        Token Value { get; set; }
        void Three(TemplateContext context) { context.ToObject(1, 2, 3); }
        void Two(TemplateContext context) { context.ToObject<int>(1, 2); }
        void Right(ScriptPrinter printer) { printer.Write(Value); }
        void Shadow(ScriptPrinter printer, string Value) { printer.Write(Value); }
        void DifferentOwner(Other printer) { printer.Write("text"); }
    }
}
"""


def picks(root: Path) -> list[tuple[str, str]]:
    assert not index_workspace(root, force=True).failed_files
    with closing(sqlite3.connect(db_file_path(root))) as db:
        db.row_factory = sqlite3.Row
        # Exercise every guard even where the installed resolver already succeeds.
        db.execute("""UPDATE relations SET resolution='ambiguous', to_symbol_id=NULL
                      WHERE usage_kind='invocation'""")
        return [
            (row["name"], row["signature"])
            for target, site in candidates(db, root)
            for row in db.execute(
                """SELECT c.name,t.signature FROM relations r
                   JOIN symbols c ON c.id=r.from_symbol_id JOIN symbols t ON t.id=?
                   WHERE r.id=?""",
                (target, site),
            )
        ]


def test_partial_and_edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "src"
    root.mkdir()
    (root / "Calls.cs").write_text(CALLS)
    (root / "Helper.cs").write_text(HELPER)
    assert picks(root) == [("Right", "private static int Pick<T>(ref int value) => value;")]
    (root / "Third.cs").write_text(OVERLOAD)
    assert picks(root) == []


def test_property_and_shadow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "src"
    root.mkdir()
    (root / "Printer.cs").write_text(PRINTER)
    assert sorted(picks(root)) == [
        ("Right", "public void Write(ScriptNode node) {}"),
        ("Three", "public void ToObject(int a, int b, int c) {}"),
    ]
    for extra in ("int d = 0", "params int[] rest"):
        (root / "Printer.cs").write_text(PRINTER.replace("int c)", f"int c, {extra})"))
        assert picks(root) == [("Right", "public void Write(ScriptNode node) {}")]
