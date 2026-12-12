"""Structural evidence for direct TypeScript singleton registrations."""

from collections import Counter
from dataclasses import dataclass, field

from tree_sitter import Language, Node, Parser, QueryCursor

from synapse.core.indexing.module_calls import _collect_bindings, _has_token, _module_query, _names
from synapse.core.models import Symbol, SymbolKind


@dataclass(frozen=True, slots=True)
class RegistrationSite:
    line: int
    token: str
    implementation: str
    descriptor: bool


@dataclass(slots=True)
class RegistrationModule:
    imports: dict[str, str]
    functions: set[str]
    exports: set[str] = field(default_factory=set)
    classes: dict[str, Symbol] = field(default_factory=dict)
    services: dict[str, Symbol] = field(default_factory=dict)
    refinements: dict[str, str] = field(default_factory=dict)
    interfaces: set[str] = field(default_factory=set)
    sites: list[RegistrationSite] = field(default_factory=list)
    reexports: set[str] = field(default_factory=set)


def _arguments(call: Node) -> list[Node]:
    arguments = call.child_by_field_name("arguments")
    return [n for n in arguments.named_children if n.type != "comment"] if arguments else []


def _reexport_paths(
    imported: list[Node], imports: dict[str, str], seen: dict[bytes, set[int]]
) -> dict[bytes, bytes]:
    paths: dict[bytes, bytes] = {}
    for name in imported:
        raw = name.text
        if raw is None or seen.get(raw) != {name.start_byte}:
            continue
        path = imports.get(raw.decode())
        if path is None or "\\" in path:
            continue
        statement = name.parent
        while statement is not None and statement.type != "import_statement":
            statement = statement.parent
        if statement is not None and not _has_token(statement, "import_attribute"):
            paths[raw] = path.encode()
    return paths


def _reexports(statements: list[Node], paths: dict[bytes, bytes]) -> set[str]:
    counts: Counter[bytes] = Counter()
    candidates: set[bytes] = set()
    for statement in statements:
        declaration = statement.child_by_field_name("declaration") or statement
        if declaration.type == "ambient_declaration":
            declaration = next(
                (child for child in declaration.named_children if not child.is_extra), declaration
            )
        if declaration.type in {
            "interface_declaration",
            "type_alias_declaration",
            "module",
            "function_signature",
        }:
            # The runtime binding query omits these module-level declarations.
            name = declaration.child_by_field_name("name")
            if name is not None and name.text is not None:
                if b"\\" in name.text:
                    return set()
                paths.pop(name.text, None)
        if statement.type != "export_statement":
            continue
        if _has_token(statement, "="):
            return set()
        source = statement.child_by_field_name("source")
        specifiers = [
            specifier
            for child in statement.named_children
            if child.type == "export_clause"
            for specifier in child.named_children
            if specifier.type == "export_specifier"
        ]
        specifiers.extend(
            child for child in statement.named_children if child.type == "namespace_export"
        )
        for specifier in specifiers:
            name = specifier.child_by_field_name("name")
            alias = specifier.child_by_field_name("alias")
            public = alias or name
            if specifier.type == "namespace_export":
                public = next(
                    (child for child in specifier.named_children if not child.is_extra), None
                )
            if public is None or public.text is None or b"\\" in public.text:
                return set()
            raw = public.text[1:-1] if public.type == "string" else public.text
            counts[raw] += 1
            if (
                specifier.type == "export_specifier"
                and alias is None
                and public.type == "identifier"
                and raw in paths
                and not _has_token(specifier, "type")
                and not _has_token(statement, "type")
                and (
                    source is None or (source.text is not None and source.text[1:-1] == paths[raw])
                )
            ):
                candidates.add(raw)
    return {raw.decode() for raw in candidates if raw in paths and counts[raw] == 1}


def registration_module(
    grammar: Language, data: bytes, symbols: list[Symbol]
) -> RegistrationModule | None:
    """Only direct top-level bindings are eligible. Reject writes and collisions."""
    tree = Parser(grammar).parse(data)
    if tree.root_node.has_error:
        return None
    captures = QueryCursor(_module_query(grammar)).captures(tree.root_node)
    # Property writes preserve local and imported constructor bindings.
    # A nested assignment in a computed key has its own capture.
    captures["binding"] = [
        node
        for node in captures.get("binding", ())
        if node.type not in {"member_expression", "subscript_expression"}
    ]
    module = _collect_bindings(captures, data, symbols)
    if module is None:
        return None
    seen: dict[bytes, set[int]] = {}
    for binding in captures["binding"]:
        for raw in _names(binding, data):
            seen.setdefault(raw, set()).add(binding.start_byte)
    by_start = {s.start_byte: s for s in symbols if s.container_id is None}
    result = RegistrationModule(dict(module.imports), set(module.exports))
    statements = tree.root_node.named_children
    if "export_name" in captures and result.imports:
        paths = _reexport_paths(captures.get("imported", []), result.imports, seen)
        if paths:
            result.reexports = _reexports(statements, paths)
    literal_keys: set[bytes] = set()
    for statement in statements:
        declaration = statement.child_by_field_name("declaration")
        exported = statement.type == "export_statement" and declaration is not None
        if exported:
            if any(child.type == "default" for child in statement.children):
                continue
        else:
            declaration = statement
        assert declaration is not None
        if declaration.type == "expression_statement":
            call = declaration.named_children[0]
            fn = call.child_by_field_name("function")
            if call.type != "call_expression" or fn is None or fn.text != b"registerSingleton":
                continue
            args = _arguments(call)
            if len(args) not in (2, 3) or args[0].type != "identifier":
                continue
            target = args[1]
            descriptor = target.type == "new_expression"
            if descriptor:
                ctor = target.child_by_field_name("constructor")
                params = _arguments(target)
                if (
                    len(args) != 2
                    or ctor is None
                    or ctor.type != "identifier"
                    or ctor.text != b"SyncDescriptor"
                    or not 1 <= len(params) <= 3
                ):
                    continue
                target = params[0]
            if target.type == "identifier":
                result.sites.append(
                    RegistrationSite(
                        fn.start_point.row + 1,
                        data[args[0].start_byte : args[0].end_byte].decode(),
                        data[target.start_byte : target.end_byte].decode(),
                        descriptor,
                    )
                )
        elif declaration.type == "class_declaration":
            if statement.child_by_field_name("decorator") or declaration.child_by_field_name(
                "decorator"
            ):
                continue
            symbol = by_start.get(declaration.start_byte)
            name = declaration.child_by_field_name("name")
            if (
                symbol
                and symbol.kind == SymbolKind.CLASS
                and name
                and seen.get(symbol.name.encode()) == {name.start_byte}
            ):
                result.classes[symbol.name] = symbol
                if exported:
                    result.exports.add(symbol.name)
        elif (
            declaration.type == "lexical_declaration"
            and declaration.child_by_field_name("kind") is not None
            and declaration.children[0].type == "const"
        ):
            for item in declaration.named_children:
                value = item.child_by_field_name("value")
                name = item.child_by_field_name("name")
                symbol = by_start.get(declaration.start_byte)
                if (
                    not symbol
                    or not name
                    or data[name.start_byte : name.end_byte] != symbol.name.encode()
                    or seen.get(symbol.name.encode()) != {name.start_byte}
                    or not value
                ):
                    continue
                if value.type == "string":
                    literal_keys.add(symbol.name.encode())
                    continue
                if value.type != "call_expression":
                    continue
                factory = value.child_by_field_name("function")
                args = _arguments(value)
                if not factory or factory.type != "identifier" or len(args) != 1:
                    continue
                arg = args[0]
                if factory.text == b"createDecorator":
                    if arg.type != "string" and not (
                        arg.type == "identifier" and arg.text in literal_keys
                    ):
                        continue
                    arity = 1
                elif factory.text == b"refineServiceDecorator" and arg.type == "identifier":
                    base = data[arg.start_byte : arg.end_byte].decode()
                    if base not in result.services and base not in result.imports:
                        continue
                    result.refinements[symbol.name] = base
                    arity = 2
                else:
                    continue
                result.services[symbol.name] = symbol
                types = value.child_by_field_name("type_arguments")
                if types and types.named_child_count == arity:
                    service_type = types.named_children[-1]
                    if (
                        service_type.type == "type_identifier"
                        and service_type.text == symbol.name.encode()
                    ):
                        result.interfaces.add(symbol.name)
                if exported:
                    result.exports.add(symbol.name)
    return result
