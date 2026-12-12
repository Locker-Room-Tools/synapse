import pytest
from tree_sitter import Language

from synapse.core.indexing import registration_module
from synapse.core.languages import get_installed_language

_IMPORT = "import {IFoo} from './foo.js';"


@pytest.fixture(scope="module")
def grammar() -> Language:
    return get_installed_language("typescript")


@pytest.mark.parametrize(
    "export",
    [
        "export { IFoo };",
        'export { IFoo } from "./foo.js";',
        "export { /* service */ IFoo, type Unrelated };",
        "export * from './another.js'; export {IFoo};",
    ],
)
def test_explicit_reexport(grammar: Language, export: str) -> None:
    module = registration_module(grammar, f"{_IMPORT}\n{export}".encode(), [])

    assert module is not None
    assert module.imports == {"IFoo": "./foo.js"}
    assert module.reexports == {"IFoo"}
    assert module.exports == set()


@pytest.mark.parametrize(
    ("imports", "exports"),
    [
        ("", "export {IFoo} from './foo.js';"),
        (_IMPORT, "export {IFoo} from './other.js';"),
        (_IMPORT, "export {IFoo} from '././foo.js';"),
        (_IMPORT, "export * from './foo.js';"),
        ("import type {IFoo} from './foo.js';", "export {IFoo};"),
        ("import {type IFoo} from './foo.js';", "export {IFoo} from './foo.js';"),
        (_IMPORT, "export type {IFoo};"),
        (_IMPORT, "export {type IFoo} from './foo.js';"),
        ("import {IFoo as IFoo} from './foo.js';", "export {IFoo};"),
        ("import {Other as IFoo} from './foo.js';", "export {IFoo} from './foo.js';"),
        (_IMPORT, "export {IFoo as Other};"),
        (_IMPORT, "export {IFoo as IFoo};"),
        (_IMPORT, "export {'IFoo'} from './foo.js';"),
        (_IMPORT, "export {IFoo, IFoo};"),
        (_IMPORT, "export {IFoo}; export {Other as IFoo} from './other.js';"),
        (_IMPORT, "export {IFoo}; export {Other as 'IFoo'} from './other.js';"),
        (_IMPORT, r"export {IFoo}; export {Other as 'I\u0046oo'} from './other.js';"),
        (_IMPORT, "export {IFoo}; export * as IFoo from './other.js';"),
        (_IMPORT, "export {IFoo}; export * as 'IFoo' from './other.js';"),
        (_IMPORT, "export {IFoo}; export interface IFoo {}"),
        (_IMPORT, "export {IFoo}; declare /* comment */ type IFoo = string;"),
        (_IMPORT, "export {IFoo}; export = IFoo;"),
        (_IMPORT + _IMPORT, "export {IFoo};"),
        (_IMPORT + "import IFoo from './other.js';", "export {IFoo};"),
        (_IMPORT + "const IFoo = other;", "export {IFoo};"),
        (_IMPORT.removesuffix(";") + ' with {type:"json"};', "export {IFoo};"),
        (r"import {IFoo} from './f\u006fo.js';", "export {IFoo};"),
        (_IMPORT, "export {IFoo}; IFoo = other;"),
        (_IMPORT, "export {IFoo}; [IFoo] = other;"),
        (_IMPORT, "export {IFoo}; IFoo++;"),
    ],
)
def test_unproven_reexport(grammar: Language, imports: str, exports: str) -> None:
    module = registration_module(grammar, f"{imports}\n{exports}".encode(), [])

    assert module is not None
    assert not module.reexports


@pytest.mark.parametrize("body", ["export {IFoo", "export {IFoo}; eval(code);"])
def test_unsafe_module(grammar: Language, body: str) -> None:
    assert registration_module(grammar, f"{_IMPORT}\n{body}".encode(), []) is None
