"""Batch-local evidence for direct function and receiver calls within a Go package."""

import re
from collections.abc import Container, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter import Node, Tree

from synapse.core.models import Symbol, SymbolKind

# Go 1.26 internal/syslist.KnownOS and KnownArch include retired targets.
_PLATFORM = re.compile(
    r"_(?:aix|android|darwin|dragonfly|freebsd|hurd|illumos|ios|js|linux|nacl|netbsd|openbsd|"
    r"plan9|solaris|wasip1|windows|zos|386|amd64|amd64p32|arm|armbe|arm64|arm64be|loong64|"
    r"mips|mipsle|mips64|mips64le|mips64p32|mips64p32le|ppc|ppc64|ppc64le|riscv|riscv64|"
    r"s390|s390x|sparc|sparc64|wasm)$"
)


def package_member(name: str) -> bool:
    return (
        name.endswith(".go") and not name.startswith((".", "_")) and not name.endswith("_test.go")
    )


@dataclass(slots=True)
class PackageFile:
    name: str
    conditional: bool
    declarations: dict[str, str | None]
    calls: set[int] = field(default_factory=set)
    receiver_calls: dict[int, str] = field(default_factory=dict)


_CALLERS = {"function_declaration", "method_declaration"}
_BINDING_SCOPES = _CALLERS | {"block"}
# Bindings block the entire scope so a second binding never wins by source order.
_SCOPES = _BINDING_SCOPES | {
    "if_statement",
    "for_statement",
    "expression_switch_statement",
    "type_switch_statement",
    "communication_case",
    "func_literal",
}


def _direct_type(base: Node) -> Node | None:
    if base.type == "pointer_type":
        return next((n for n in base.named_children if n.type == "type_identifier"), None)
    return base if base.type == "type_identifier" else None


def _binding_type(binding: Node, before: int) -> Node | None:
    """Accept a direct type, or a single local bound by a literal or type assertion."""
    declaration = binding.parent
    if declaration and declaration.type == "expression_list":
        declaration = declaration.parent
    if not declaration or declaration.end_byte > before:
        return None
    if declaration.type not in ("parameter_declaration", "var_spec", "short_var_declaration"):
        return None
    base = declaration.child_by_field_name("type")
    if base:
        base = _direct_type(base)
    else:
        if declaration.type == "short_var_declaration":
            left = declaration.child_by_field_name("left")
            if not left or left.named_child_count != 1:
                return None
            values = declaration.child_by_field_name("right")
        else:
            if len(declaration.children_by_field_name("name")) != 1:
                return None
            values = declaration.child_by_field_name("value")
        if not values or values.named_child_count != 1:
            return None
        value: Node | None = values.named_child(0)
        if value and value.type == "type_assertion_expression":
            asserted = value.child_by_field_name("type")
            return _direct_type(asserted) if asserted else None
        if value and value.type == "unary_expression":
            operator = value.child_by_field_name("operator")
            if operator and operator.type == "&":
                value = value.child_by_field_name("operand")
        if not value or value.type != "composite_literal":
            return None
        base = value.child_by_field_name("type")
    return base if base and base.type == "type_identifier" else None


def _selector_owner(
    operand: Node,
    bindings: dict[tuple[int, bytes], Node | None],
    methods: Container[int],
    ranges: dict[int, bytes] | None = None,
) -> bytes | None:
    """Require a single lexical binding in the body of a non-generic caller."""
    name = operand.text
    if not name or name == b"_":
        return None
    owner: bytes | None = None
    child = operand
    while parent := child.parent:
        if parent.type == "func_literal":
            return None
        key = (parent.id, name)
        if key in bindings:
            binding = bindings[key]
            if not binding or owner:
                return None
            if parent.type in _BINDING_SCOPES:
                base = _binding_type(binding, operand.start_byte)
                owner = base.text if base else None
            elif (
                ranges
                and parent.type == "for_statement"
                and child == parent.child_by_field_name("body")
            ):
                owner = ranges.get(binding.id)
            if not owner:
                return None
        # A local type or alias can change the meaning of T at the declaration.
        if owner and (parent.id, owner) in bindings and parent.type not in _CALLERS:
            return None
        if parent.type in _CALLERS:
            if child != parent.child_by_field_name("body") or parent.child_by_field_name(
                "type_parameters"
            ):
                return None
            if parent.type == "method_declaration" and parent.start_byte not in methods:
                return None
            return owner or b"@" + name
        child = parent
    return None


def _receiver_calls(
    captures: Sequence[tuple[int, dict[str, list[Node]]]],
    member: PackageFile,
    imports: set[bytes] | None,
) -> dict[int, str | None]:
    """Collect direct methods, field and result types, and unshadowed selectors."""

    def local_type(node: Node | None) -> str | None:
        name = node.text if node else None
        if not name or imports is None or name in imports:
            return None
        return name.decode("utf8", "replace")

    methods: dict[int, str | None] = {}
    selectors: list[tuple[Node, Node, Node | None]] = []
    chains: dict[int, Node] = {}
    loops: list[tuple[Node, Node, Node]] = []
    for _, match in captures:
        if method := match.get("package.method"):
            result = match.get("package.method_result")
            result_name = local_type(result[0] if result else None)
            methods[method[0].start_byte] = (
                "[]" + result_name if result_name and "package.slice" in match else result_name
            )
        if element := match.get("package.element"):
            loops.append(
                (element[0], match["package.range_operand"][0], match["package.range_method"][0])
            )
        if field_name := match.get("package.field"):
            name = field_name[0].text
            if not name or name == b"_":
                continue
            struct = match["package.struct"][0].text or b""
            field_key = (struct + b"." + name + b".").decode("utf8", "replace")
            base = _direct_type(match["package.field_type"][0])
            member.declarations[field_key] = (
                None if field_key in member.declarations else local_type(base)
            )
        if first := match.get("package.first"):
            chains[first[0].start_byte] = match["package.next"][0]
        if operands := match.get("package.operand"):
            fields = match.get("package.via")
            selectors.append(
                (operands[0], match["package.selected"][0], fields[0] if fields else None)
            )
    if not selectors:
        return methods

    bindings: dict[tuple[int, bytes], Node | None] = {}
    for _, match in captures:
        for binding in match.get("shadow", ()):
            parent = binding.parent
            while parent and parent.type not in _SCOPES:
                parent = parent.parent
            if not parent or parent.type == "func_literal":
                continue
            declaration = binding.parent
            if declaration and declaration.type == "parameter_declaration":
                # A function type can declare unrelated names even inside a block.
                parameters = declaration.parent
                if binding.type != "identifier" or not parameters or parameters.parent != parent:
                    continue
                if parameters == parent.child_by_field_name("result"):
                    bindings[parent.id, binding.text or b""] = None
                    continue
            key = (parent.id, binding.text or b"")
            bindings[key] = None if key in bindings else binding

    ranges: dict[int, bytes] = {}
    for value, receiver, method_name in loops:
        owner = _selector_owner(receiver, bindings, methods)
        if owner and not owner.startswith(b"@") and imports is not None and owner not in imports:
            ranges[value.id] = owner + b"." + (method_name.text or b"") + b"()[]"

    for operand, selected, via in selectors:
        if owner := _selector_owner(operand, bindings, methods, ranges):
            ranged = owner.endswith(b"()[]")
            variable = owner.startswith(b"@")
            if variable and (via or imports is None or owner[1:] in imports):
                continue
            if via:
                if ranged or imports is None or owner in imports:
                    continue
                owner += b"." + (via.text or b"")
            target = (owner + b"." + (selected.text or b"")).decode("utf8", "replace")
            if via or variable or ranged:
                # Only observed selectors need invalidation when a binding changes.
                member.declarations[target] = None
            member.receiver_calls[selected.start_byte] = target
            if not ranged and (outer := chains.get(selected.start_byte)):
                chain = target + "()." + (outer.text or b"").decode("utf8", "replace")
                member.declarations[chain] = None
                member.receiver_calls[outer.start_byte] = chain
    return methods


def _factory_initializers(
    captures: Sequence[tuple[int, dict[str, list[Node]]]],
    member: PackageFile,
    imports: set[bytes] | None,
) -> dict[int, str]:
    """Record direct result types and match initializers to package symbols by offset."""
    if member.conditional or imports is None:
        return {}
    initializers: dict[int, str] = {}
    for _, match in captures:
        if factory := match.get("package.factory"):
            result = match["package.result"][0].text
            if result and result not in imports:
                name = (factory[0].text or b"").decode("utf8", "replace")
                member.declarations[f"{name}()"] = result.decode("utf8", "replace")
        if variable := match.get("package.variable"):
            callee = match["package.initializer"][0].text
            if (
                callee
                and callee not in imports
                and len(variable[0].children_by_field_name("name")) == 1
            ):
                initializers[variable[0].start_byte] = callee.decode("utf8", "replace")
    return initializers


def package_file(
    language: str,
    path: Path,
    source: bytes,
    tree: Tree,
    symbols: Sequence[Symbol],
    captures: Sequence[tuple[int, dict[str, list[Node]]]],
) -> PackageFile | None:
    if language != "go" or not package_member(path.name) or tree.root_node.has_error:
        return None
    packages = [s for s in symbols if s.kind == SymbolKind.PACKAGE]
    if len(packages) != 1 or packages[0].name == "_":
        return None
    stem = path.name.partition(".")[0].removesuffix("_test")
    conditional = bool(
        _PLATFORM.search(stem)
        or re.search(rb"//\s*(?:go:build|\+build)", source)
        or any(
            s.kind == SymbolKind.IMPORT and (s.name in ('"C"', "`C`") or "\\" in s.name)
            for s in symbols
        )
    )
    # const_spec names after the first do not all have symbol rows.
    declarations: dict[str, str | None] = {
        (node.text or b"").decode("utf8", "replace"): None
        for _, match in captures
        for node in match.get("package.constant", ())
    }
    imports: set[bytes] | None = set()
    for _, match in captures:
        if "barrier" in match:
            imports = None
        if imports is not None:
            imports.update(
                n.text or b"" for n in match.get("shadow", ()) if n.type == "package_identifier"
            )
        for path_node in match.get("package.import", ()):
            path_text = (path_node.text or b"").decode("utf8", "replace")[1:-1]
            local = path_text.rpartition("/")[2]
            declarations[local] = None
            if imports is not None:
                imports.add(local.encode())
    member = PackageFile(packages[0].name, conditional, declarations)
    methods = _receiver_calls(captures, member, imports) if not conditional else {}
    initializers = _factory_initializers(captures, member, imports)
    owners = {node.start_byte for _, match in captures for node in match.get("package.owner", ())}
    for symbol in symbols:
        if symbol.container_id != packages[0].id or symbol.kind == SymbolKind.IMPORT:
            continue
        name = symbol.name
        # T. records whether the package has a unique, unconditional defined
        # type T. Aliases and conditional declarations veto competing owners.
        if symbol.native_kind in ("type_spec", "type_alias"):
            key = f"{name}."
            defined = symbol.start_byte in owners and symbol.kind != SymbolKind.INTERFACE
            declarations[key] = (
                symbol.id if defined and not conditional and key not in declarations else None
            )
        if symbol.kind == SymbolKind.METHOD:
            key = (symbol.qualified_name or "").partition(".")[2]
            eligible = symbol.start_byte in methods and name != "_" and key not in declarations
            declarations[key] = symbol.id if eligible else None
            if eligible and (result := methods[symbol.start_byte]):
                declarations[f"{key}()"] = result
            continue
        # An initializer occupies the same namespace as other declarations.
        if (
            symbol.native_kind == "var_spec"
            and name not in declarations
            and symbol.start_byte in initializers
        ):
            declarations[name] = "=" + initializers[symbol.start_byte]
            continue
        if (
            not conditional
            and symbol.kind == SymbolKind.FUNCTION
            and name not in declarations
            and name not in ("init", "_")
        ):
            declarations[name] = symbol.id
        else:
            declarations[name] = None
    return member


def package_targets(members: Sequence[PackageFile | None]) -> dict[str, str]:
    """Fail closed for incomplete directories and ambiguous package membership."""
    if len({m.name for m in members if m and not m.conditional}) != 1:
        return {}
    targets: dict[str, str | None] = {}
    for member in members:
        if member is None:
            return {}
        for name, target in member.declarations.items():
            targets[name] = None if name in targets else target
    result: dict[str, str] = {}
    for key, target in targets.items():
        if target is None or key.endswith((".", "()")) or target.startswith("="):
            continue
        owner, dot, _ = key.partition(".")
        if dot and not targets.get(f"{owner}."):
            continue
        result[key] = target
    # Only observed T.field.M calls need a target when the field type changes.
    for key in targets:
        if key.count(".") != 2 or key.endswith(".") or "()" in key:
            continue
        field_key, _, method = key.rpartition(".")
        owner = field_key.partition(".")[0]
        field_type = targets.get(f"{field_key}.")
        if (
            field_type
            and targets.get(f"{owner}.")
            and (target := result.get(f"{field_type}.{method}"))
        ):
            result[key] = target
    # Resolve @variable.M through variable = Factory() and Factory() -> T.
    aliases: dict[str, str] = {}
    for key in targets:
        if not key.startswith("@") or "()" in key:
            continue
        variable, _, method = key[1:].partition(".")
        initializer = targets.get(variable)
        if not initializer or not initializer.startswith("="):
            continue
        factory = initializer[1:]
        result_type = targets.get(f"{factory}()")
        if result_type and factory in result:
            direct = f"{result_type}.{method}"
            if target := result.get(direct):
                result[key] = target
                aliases[key] = direct
    # T.M().N and T.M()[].N both depend on the result type of M.
    for key in targets:
        first, chain, method = key.partition("()[]." if "()[]." in key else "().")
        if not chain or first not in result:
            continue
        result_type = targets.get(f"{aliases.get(first, first)}()")
        if chain == "()[].":
            if not result_type or not result_type.startswith("[]"):
                continue
            result_type = result_type[2:]
        if result_type and (target := result.get(f"{result_type}.{method}")):
            result[key] = target
    return result
