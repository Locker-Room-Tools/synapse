"""Offline tree-sitter probe for selected declarations in registration-shaped source."""

from dataclasses import dataclass
from functools import cache
from typing import Literal

from tree_sitter import Node, Parser, Query, QueryCursor

from synapse.core.languages import (
    GrammarNotInstalledError,
    get_installed_language,
    to_treesitter_name,
)
from synapse.core.models import Symbol

MAX_FILE_BYTES = 256 * 1024
MAX_SITES = 4
MAX_EXPRESSION_BYTES = 240

_QUERIES = {
    "typescript": """
        ((program (expression_statement
          (call_expression
            function: (identifier) @registrar
            arguments: (arguments) @positional_arguments)
          @expression))
         (#eq? @registrar "registerSingleton"))
    """,
    "csharp": """
        ((compilation_unit (global_statement (expression_statement
          (invocation_expression
            function: (member_access_expression name: (generic_name
              (identifier) @registrar (type_argument_list) @type_arguments))
            arguments: (argument_list) @invocation_arguments)
          @expression)))
         (#any-of? @registrar "AddSingleton" "AddScoped" "AddTransient"))
    """,
    "python": """
        ((module (call
          function: (attribute object: (identifier) @receiver attribute: (identifier) @registrar)
          arguments: (argument_list (keyword_argument
            name: (identifier) @keyword value: (identifier) @argument)))
          @expression)
         (#eq? @receiver "binder")
         (#eq? @registrar "bind")
         (#eq? @keyword "to"))
    """,
    "go": """
        ((source_file (var_declaration (var_spec value: (expression_list
          (call_expression
            function: (selector_expression operand: (identifier) @receiver
              field: (field_identifier) @registrar)
            arguments: (argument_list (identifier) @argument))
          @expression))))
         (#eq? @receiver "fx")
         (#eq? @registrar "Provide"))
    """,
}
_DECLARATIONS = {
    "typescript": "class_declaration",
    "csharp": "class_declaration",
    "python": "class_definition",
    "go": "function_declaration",
}

Status = Literal[
    "scanned",
    "unsupported-language",
    "source-too-large",
    "invalid-utf8",
    "missing-grammar",
    "syntax-errors",
    "selection-outside-scope",
]


@dataclass(frozen=True, slots=True)
class RegistrationSite:
    file: str
    line: int
    end_line: int
    argument_line: int
    argument_byte_column: int
    argument: str
    expression: str


@dataclass(frozen=True, slots=True)
class RegistrationProbe:
    status: Status
    matches: int = 0
    omitted: int = 0
    sites: tuple[RegistrationSite, ...] = ()
    evidence: Literal["same-file-spelling"] = "same-file-spelling"


@cache
def _query(language: str) -> Query:
    return Query(get_installed_language(to_treesitter_name(language)), _QUERIES[language])


def _direct_declarations(root: Node, kind: str) -> list[Node]:
    declarations = []
    for child in root.named_children:
        if child.type in {"export_statement", "decorated_definition"}:
            wrapped = child.child_by_field_name("declaration") or child.child_by_field_name(
                "definition"
            )
            if wrapped is None:
                continue
            child = wrapped
        if child.type == kind:
            declarations.append(child)
    return declarations


def _arguments(node: Node) -> list[Node]:
    return [child for child in node.named_children if not child.is_extra]


def scan_registrations(symbol: Symbol, source: bytes) -> RegistrationProbe:
    """Scan only the selected declaration's file, using preserved source bytes.

    A site records an argument spelling and its source coordinates. It carries no
    resolver result and never becomes a relation or a caller of the declaration.
    """
    language = symbol.language
    if language not in _QUERIES:
        return RegistrationProbe("unsupported-language")
    if len(source) > MAX_FILE_BYTES:
        return RegistrationProbe("source-too-large")
    try:
        source.decode("utf-8")
    except UnicodeDecodeError:
        return RegistrationProbe("invalid-utf8")
    try:
        grammar = get_installed_language(to_treesitter_name(language))
    except GrammarNotInstalledError:
        return RegistrationProbe("missing-grammar")
    root = Parser(grammar).parse(source).root_node
    if root.has_error:
        return RegistrationProbe("syntax-errors")

    spelling = symbol.name.encode()
    declarations = [
        declaration
        for declaration in _direct_declarations(root, _DECLARATIONS[language])
        if (name := declaration.child_by_field_name("name")) is not None
        and source[name.start_byte : name.end_byte] == spelling
    ]
    if (
        len(declarations) != 1
        or declarations[0].start_byte != symbol.start_byte
        or declarations[0].end_byte != symbol.end_byte
    ):
        return RegistrationProbe("selection-outside-scope")

    matches = 0
    sites: list[RegistrationSite] = []
    for _, captures in QueryCursor(_query(language)).matches(root):
        if "positional_arguments" in captures:
            arguments = _arguments(captures["positional_arguments"][0])
            if len(arguments) < 2:
                continue
            argument = arguments[1]
        elif "type_arguments" in captures:
            arguments = _arguments(captures["type_arguments"][0])
            if len(arguments) != 2 or _arguments(captures["invocation_arguments"][0]):
                continue
            argument = arguments[1]
        else:
            argument = captures["argument"][0]
        if argument.type != "identifier":
            continue
        if source[argument.start_byte : argument.end_byte] != spelling:
            continue
        expression = captures["expression"][0]
        matches += 1
        if (
            len(sites) == MAX_SITES
            or expression.end_byte - expression.start_byte > MAX_EXPRESSION_BYTES
        ):
            continue
        sites.append(
            RegistrationSite(
                file=symbol.file_path,
                line=expression.start_point.row + 1,
                end_line=expression.end_point.row + 1,
                argument_line=argument.start_point.row + 1,
                argument_byte_column=argument.start_point.column + 1,
                argument=symbol.name,
                expression=source[expression.start_byte : expression.end_byte].decode("utf-8"),
            )
        )
    return RegistrationProbe("scanned", matches, matches - len(sites), tuple(sites))
