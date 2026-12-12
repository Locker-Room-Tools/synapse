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

    (platform / "descriptors.ts").write_text("export class SyncDescriptor {}")
    (src / "implementation.ts").write_text("export class Impl {}")
    (src / "expanded.ts").write_text(
        imports + "import { Impl as Service } from './implementation.js';\n"
        "import {SyncDescriptor as W} from './vs/platform/instantiation/common/descriptors.js';\n"
        "registerSingleton(Token, Service);\n"
        "registerSingleton(Token, new W(Service));\n"
        "registerSingleton(Token, class {});\n"
        "registerSingleton(Token, Service as unknown as Ctor);\n"
    )
    (src / "constant.ts").write_text(
        imports
        + "import { createDecorator } from './vs/platform/instantiation/common/instantiation.js';\n"
        "class Impl {}\n"
        "const key = 'key'; const Good = createDecorator(key);\n"
        "let other = 'mutable'; const Bad = createDecorator(other);\n"
        "registerSingleton(Good, Impl);\nregisterSingleton(Bad, Impl);"
    )
    (src / "veto.ts").write_text(
        imports + "import type { Impl } from './implementation.js';\n"
        "class SyncDescriptor {}\nabstract class Abstract {}\n"
        "registerSingleton(Token, Impl);\n"
        "registerSingleton(Token, new SyncDescriptor(Abstract));\n"
        "registerSingleton(Token, Abstract);"
    )
    manifest.write_text(json.dumps(candidates(tmp_path)))
    expanded = subprocess.check_output(
        ["node", script, str(tmp_path), str(manifest), "--targets"], text=True
    )
    checked = json.loads(expanded)["rows"]
    assert len(checked) == 15
    confirmed = sorted(
        (row["key"].split(":")[0], row["shape"]) for row in checked if row["confirmed"]
    )
    assert confirmed == [
        ("src/alias.ts", "local"),
        ("src/constant.ts", "local"),
        ("src/expanded.ts", "asserted-imported"),
        ("src/expanded.ts", "descriptor"),
        ("src/expanded.ts", "imported"),
        ("src/expanded.ts", "inline"),
        ("src/positive.ts", "local"),
        ("src/refined.ts", "local"),
        ("src/remote.ts", "imported"),
    ]
    assert {row["id"] for row in checked if row["confirmed"]} == {"Good", "Token", "ID"}
    assert {
        row["classSite"] for row in checked if row["shape"] in {"descriptor", "asserted-imported"}
    } == {"src/implementation.ts:1"}

    (tmp_path / "setup.ts").write_text(imports.replace("'./", "'./src/") + body)
    workspace = subprocess.check_output(
        ["node", script, str(tmp_path), str(manifest), "--workspace-targets"], text=True
    )
    additional = [row for row in json.loads(workspace)["rows"] if row not in checked]
    assert len(additional) == 1
    assert additional[0]["confirmed"] and additional[0]["callSite"] == "setup.ts:4"
