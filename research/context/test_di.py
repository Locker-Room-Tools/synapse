"""Labeled controls for the compiler audit, independent of the VS Code archive."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from research.context.di import candidates


def test_bindings(tmp_path: Path) -> None:
    script = os.environ.get("DI_CHECKER")
    if not script:
        pytest.skip("Compile the TypeScript checker and set DI_CHECKER per DI.md")
    src = tmp_path / "src"
    platform = src / "vs/platform/instantiation/common"
    platform.mkdir(parents=True)
    (platform / "extensions.ts").write_text(
        "export function registerSingleton(id: unknown, ctor: unknown) {}"
    )
    (platform / "instantiation.ts").write_text(
        "export function createDecorator(id: string) { return id; }\n"
        "export function refineServiceDecorator(id: string) { return id; }"
    )
    (src / "tokens.ts").write_text(
        "import { createDecorator } from './vs/platform/instantiation/common/instantiation.js';\n"
        "export const ID = createDecorator('test');"
    )
    imports = (
        "import { registerSingleton } from './vs/platform/instantiation/common/extensions.js';\n"
        "import { ID as Token } from './tokens.js';\n"
    )
    body = "class Impl {}\nregisterSingleton(Token, /* 🚀 */ Impl);\n"
    (src / "positive.ts").write_text(imports + body)
    (src / "callee.ts").write_text(
        "function registerSingleton(id: unknown, ctor: unknown) {}\n"
        "import { ID as Token } from './tokens.js';\n" + body
    )
    (src / "token.ts").write_text(
        imports.splitlines()[0] + "\nfunction createDecorator(id: string) { return id; }\n"
        "const Token = createDecorator('test');\n" + body
    )
    (src / "alias.ts").write_text(
        (imports + body)
        .replace("registerSingleton", "bind")
        .replace("import { bind }", "import { registerSingleton as bind }")
    )
    (src / "other.ts").write_text("export { ID } from './tokens.js'; export class Impl {}")
    (src / "remote.ts").write_text(
        imports + "import { Impl } from './other.js';\nregisterSingleton(Token, Impl);"
    )
    (src / "refined.ts").write_text(
        imports + "import { refineServiceDecorator as refine } "
        "from './vs/platform/instantiation/common/instantiation.js';\n"
        "const Base = refine(Token); const ID = refine(Base);\n" + body.replace("(Token,", "(ID,")
    )
    data = candidates(tmp_path)
    manifest = tmp_path / "sites.json"
    manifest.write_text(json.dumps(data))
    result = subprocess.check_output(["node", script, str(tmp_path), str(manifest)], text=True)
    rows = json.loads(result)["rows"]
    assert len(rows) == 6
    assert sum((row["service"] or "").count(" -> ") for row in rows) == 2
    assert {
        row["key"].split(":")[0]: (
            row["candidate"],
            row["registrar"],
            row["implementation"],
            bool(row["service"]),
        )
        for row in rows
    } == {
        "src/refined.ts": (True, True, True, True),
        "src/positive.ts": (True, True, True, True),
        "src/callee.ts": (True, False, True, True),
        "src/token.ts": (True, True, True, False),
        "src/alias.ts": (False, True, True, True),
        "src/remote.ts": (False, True, False, True),
    }
