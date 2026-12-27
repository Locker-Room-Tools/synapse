"""Supported language registry and tree-sitter name helpers."""

from collections.abc import Iterable
from dataclasses import dataclass
from dataclasses import replace as _replace
from enum import StrEnum
from pathlib import Path


class ReferenceExtraction(StrEnum):
    """How completely a language's reference query covers real usage syntax."""

    NONE = "none"
    PARTIAL = "partial"
    # Reserved: requires demonstrated near-complete usage coverage.
    BROAD = "broad"


@dataclass(frozen=True, slots=True)
class ReferenceSyntax:
    """Grammar node and field names a structural reference resolver needs.

    The resolver itself is language-agnostic; every syntax-specific fact it relies on
    is named here. A language without this block resolves by unique name only.
    """

    # Dotted names: `(qualified_name qualifier: ... name: ...)`.
    qualified_types: tuple[str, ...] = ()
    # Alias-qualified names such as C# `global::System.String`.
    alias_qualified_types: tuple[str, ...] = ()
    qualifier_field: str = "qualifier"
    name_field: str = "name"
    # Member access: `(member_access_expression expression: <receiver> name: <member>)`.
    member_access_types: tuple[str, ...] = ()
    receiver_field: str = "expression"
    # Member-name field on member-access nodes when it differs from name_field
    # (Python's `attribute` node uses `attribute`, not `name`).
    member_name_field: str = ""
    # Declarations that establish the enclosing namespace for a byte range.
    namespace_types: tuple[str, ...] = ()
    # Import/using directives contributing in-scope namespaces and aliases.
    import_types: tuple[str, ...] = ()
    # Nodes binding one name to a syntactically declared type via `type`/`name` fields.
    binder_types: tuple[str, ...] = ()
    # Declarator style: `(variable_declaration type: T (variable_declarator name: N))`.
    declarator_parent_types: tuple[str, ...] = ()
    declarator_type: str = ""
    type_field: str = "type"
    # Tried in order; `foreach` binds its variable under `left`, most nodes under `name`.
    binder_name_fields: tuple[str, ...] = ("name",)
    # Fallback when a binder's name is an unnamed child (Python `typed_parameter`):
    # the first child of one of these literal node types names the binding.
    binder_name_child_types: tuple[str, ...] = ()
    # Value fields inspected when a binder carries no type annotation: a direct
    # constructor-style call (`x = Foo(...)`) binds x to Foo, subject to the
    # resolver's unique-type gate.
    binder_value_fields: tuple[str, ...] = ()
    call_types: tuple[str, ...] = ()
    call_function_field: str = "function"
    # Callables whose explicit return annotation types a factory-call receiver.
    callable_types: tuple[str, ...] = ()
    return_type_field: str = "return_type"
    # Dotted type expressions readable as one type name (Python `attribute`).
    dotted_type_types: tuple[str, ...] = ()
    # Receiver spellings that denote the enclosing type instance (`self`, `cls`).
    self_receivers: tuple[str, ...] = ()
    # Explicit type evidence on expressions and on the first direct base.
    typed_expressions: tuple[str, ...] = ()
    expression_wrappers: tuple[str, ...] = ()
    method_owners: tuple[str, ...] = ()
    implicit_types: tuple[str, ...] = ()
    iteration_type: str = ""
    sequence_types: tuple[str, ...] = ()
    conditional_types: tuple[str, ...] = ()
    base_receiver: str = ""
    base_list_type: str = ""
    # Type wrappers to unwrap when reading a declared type (nullable, array, generic).
    type_wrapper_types: tuple[str, ...] = ()
    # Generic type applications whose first child names the constructed type.
    generic_types: tuple[str, ...] = ()
    identifier_escape: str = ""
    # Scalar keywords can establish a receiver without an indexed declaration.
    scalar_type: str = ""
    scalar_names: frozenset[str] = frozenset()
    # Other type nodes that name no indexable declaration.
    opaque_type_types: tuple[str, ...] = ()
    # Ancestors that delimit a binder's scope; the nearest one wins.
    scope_types: tuple[str, ...] = ()
    # Ancestors that delimit a real variable frame (Python: functions and modules,
    # not `if` blocks). Empty means the whole file is one frame. Rebinding a name in
    # a nested scope of the SAME frame voids type proof; a nested frame does not.
    frame_types: tuple[str, ...] = ()
    # Parameter-list nodes whose untyped children still bind names locally.
    parameter_list_types: tuple[str, ...] = ()
    # Import nodes that bind a local alias (`import x as y`, `from m import x as y`);
    # the alias shadows type names like any untyped binding. References are never
    # resolved *through* the alias (documented as import-scope-narrowing).
    alias_import_types: tuple[str, ...] = ()
    alias_field: str = "alias"
    # Binders that introduce names with no type evidence (loop targets, `as`
    # targets, comprehension targets, walrus): recorded as untyped bindings that
    # shadow type names but never prove a type.
    untyped_binder_types: tuple[str, ...] = ()
    # Local callable declarations visible throughout the enclosing block.
    local_function_type: str = ""
    # Wrapper holding a decorated definition together with its decorators.
    decorator_wrapper_types: tuple[str, ...] = ()
    decorator_types: tuple[str, ...] = ()
    # Decorator names that make a callable static (its first parameter is not an
    # instance receiver regardless of spelling).
    static_decorators: tuple[str, ...] = ()
    # Whether a callable definition binds its own name in the enclosing scope.
    callable_defs_bind_names: bool = False


@dataclass(frozen=True, slots=True)
class LanguageSpec:
    """Static metadata for one supported language."""

    id: str
    tree_sitter_name: str
    extensions: tuple[str, ...]
    query_dir: str
    # Separator used when joining nested symbol names into qualified names.
    name_separator: str = "."
    # Whether ALL-CAPS fields/variables idiomatically denote constants.
    uppercase_constants: bool = True
    # Reference-extraction coverage advertised to consumers of find_references.
    reference_extraction: ReferenceExtraction = ReferenceExtraction.PARTIAL
    # Usage-kind ids the reference query is known to capture.
    reference_usage_kinds: tuple[str, ...] = ()
    # Usage-kind ids whose syntax proves control transfers into the target: a strict
    # subset of reference_usage_kinds. Empty means the language yields no call evidence,
    # so a consumer must report its references neutrally rather than guessing a call
    # from either endpoint's declaration kind.
    call_usage_kinds: tuple[str, ...] = ()
    # Known extraction gaps, as short machine-readable ids.
    reference_limitations: tuple[str, ...] = ()
    # Grammar facts enabling structural resolution; absent means unique-name only.
    reference_syntax: ReferenceSyntax | None = None
    # Declarations that scope everything after them rather than a braced body, so
    # their symbol range must be widened to their parent's (C# file-scoped namespaces).
    file_scoped_container_types: tuple[str, ...] = ()
    # Leading syntax included in the source range but outside the declaration header.
    signature_prefix_field: str | None = None
    # Ancestors that prevent an ordered same-file call proof.
    indirect_call_ancestors: frozenset[str] = frozenset()
    # Impossible name-only targets for untyped @dispatch.external captures.
    external_non_target_kinds: tuple[str, ...] = ()
    # Value declarations that cannot be the target of an object creation.
    creation_non_target_kinds: tuple[str, ...] = ()


CSHARP_REFERENCE_SYNTAX = ReferenceSyntax(
    qualified_types=("qualified_name",),
    alias_qualified_types=("alias_qualified_name",),
    member_access_types=("member_access_expression",),
    namespace_types=("namespace_declaration", "file_scoped_namespace_declaration"),
    import_types=("using_directive",),
    binder_types=(
        "parameter",
        "property_declaration",
        "catch_declaration",
        "foreach_statement",
        "declaration_pattern",
        "tuple_element",
    ),
    declarator_parent_types=("variable_declaration",),
    declarator_type="variable_declarator",
    binder_name_fields=("name", "left"),
    self_receivers=("this",),
    base_receiver="base",
    base_list_type="base_list",
    typed_expressions=("cast_expression", "object_creation_expression"),
    expression_wrappers=("parenthesized_expression",),
    method_owners=(
        "class_declaration",
        "record_declaration",
        "struct_declaration",
        "interface_declaration",
    ),
    implicit_types=("implicit_type",),
    iteration_type="foreach_statement",
    sequence_types=("IEnumerable", "IReadOnlyList", "IReadOnlyCollection", "IList", "List"),
    conditional_types=("preproc_if", "preproc_elif", "preproc_else"),
    type_wrapper_types=("nullable_type",),
    untyped_binder_types=(
        "implicit_parameter",
        "local_function_statement",
        "declaration_expression",
    ),
    local_function_type="local_function_statement",
    binder_name_child_types=("identifier", "implicit_parameter"),
    generic_types=("generic_name",),
    identifier_escape="@",
    scalar_type="predefined_type",
    scalar_names=frozenset(
        [
            "bool",
            "byte",
            "sbyte",
            "char",
            "short",
            "ushort",
            "int",
            "uint",
            "long",
            "ulong",
            "float",
            "double",
            "decimal",
        ]
    ),
    opaque_type_types=("implicit_type",),
    scope_types=(
        "block",
        "lambda_expression",
        "method_declaration",
        "constructor_declaration",
        "local_function_statement",
        "property_declaration",
        "class_declaration",
        "struct_declaration",
        "record_declaration",
        "interface_declaration",
        "enum_declaration",
        "compilation_unit",
    ),
    frame_types=(
        "lambda_expression",
        "anonymous_method_expression",
        "method_declaration",
        "constructor_declaration",
        "local_function_statement",
        "property_declaration",
        "class_declaration",
        "struct_declaration",
        "record_declaration",
        "interface_declaration",
        "enum_declaration",
        "compilation_unit",
    ),
)

PYTHON_REFERENCE_SYNTAX = ReferenceSyntax(
    member_access_types=("attribute",),
    receiver_field="object",
    member_name_field="attribute",
    binder_types=("assignment", "typed_parameter", "typed_default_parameter"),
    binder_name_fields=("name", "left"),
    binder_name_child_types=("identifier",),
    binder_value_fields=("right",),
    call_types=("call",),
    callable_types=("function_definition",),
    dotted_type_types=("attribute", "dotted_name"),
    type_field="type",
    type_wrapper_types=("type",),
    generic_types=("generic_type",),
    self_receivers=("self", "cls"),
    scope_types=("module", "block", "function_definition", "class_definition", "lambda"),
    frame_types=("module", "function_definition", "class_definition", "lambda"),
    parameter_list_types=("parameters", "lambda_parameters"),
    alias_import_types=("aliased_import",),
    untyped_binder_types=(
        "for_statement",
        "as_pattern_target",
        "named_expression",
        "for_in_clause",
    ),
    decorator_wrapper_types=("decorated_definition",),
    decorator_types=("decorator",),
    static_decorators=("staticmethod", "abstractstaticmethod"),
    callable_defs_bind_names=True,
)


def _language(name: str, *extensions: str) -> LanguageSpec:
    return LanguageSpec(id=name, tree_sitter_name=name, extensions=extensions, query_dir=name)


LANGUAGES: dict[str, LanguageSpec] = {
    spec.id: spec
    for spec in (
        _replace(_language("ada", ".adb", ".ads", ".ada"), uppercase_constants=False),
        _replace(_language("angular_template"), tree_sitter_name="html"),
        _replace(
            _language("assembly", ".asm", ".s"), tree_sitter_name="asm", uppercase_constants=False
        ),
        _language("astro", ".astro"),
        _language("awk", ".awk"),
        _language("bash", ".sh", ".bash", ".bats"),
        _replace(
            _language("c", ".c", ".h"),
            reference_usage_kinds=("invocation",),
            call_usage_kinds=("invocation",),
            reference_limitations=("prior-same-file-functions", "preprocessor", "indirect-calls"),
            # Arguments may belong to a macro. Unevaluated and conditional sites stay neutral.
            indirect_call_ancestors=frozenset(
                {
                    "argument_list",
                    "preproc_if",
                    "preproc_ifdef",
                    "sizeof_expression",
                    "alignof_expression",
                    "generic_expression",
                    "type_descriptor",
                    "attribute_specifier",
                    "function_declarator",
                }
            ),
        ),
        _language("clojure", ".clj", ".cljs", ".cljc", ".bb"),
        _replace(_language("cobol", ".cob", ".cbl", ".cobol", ".cpy"), uppercase_constants=False),
        _replace(
            _language("common_lisp", ".lisp", ".lsp", ".cl", ".asd"), tree_sitter_name="commonlisp"
        ),
        _replace(
            _language("cpp", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"), name_separator="::"
        ),
        _replace(_language("crystal", ".cr"), name_separator="::"),
        _replace(
            _language("csharp", ".cs"),
            query_dir="c_sharp",
            reference_usage_kinds=(
                "member-access",
                "invocation",
                "nameof",
                "object-creation",
                "generic-type",
                "type-argument",
                "declared-type",
                "return-type",
                "type-literal",
                "cast-and-pattern",
                "attribute",
                "base-type",
            ),
            # `new T(...)` transfers control into a constructor exactly as an invocation
            # does; every other advertised kind is a type position, a metadata position,
            # or a member read that proves nothing about control flow.
            call_usage_kinds=("invocation", "object-creation"),
            reference_limitations=(
                # A member-access receiver is not itself captured, so a static access such
                # as `EndpointTags.Servers` records the member but not the type.
                "static-receiver-types",
                "extension-methods",
                "inherited-members",
                "partial-classes",
            ),
            creation_non_target_kinds=(
                "property",
                "field",
                "variable",
                "constant",
                "function",
                "method",
            ),
            reference_syntax=CSHARP_REFERENCE_SYNTAX,
            file_scoped_container_types=("file_scoped_namespace_declaration",),
        ),
        _replace(_language("cuda", ".cu", ".cuh", ".cuda"), name_separator="::"),
        _language("d", ".d", ".di"),
        _language("dart", ".dart"),
        _language("elixir", ".ex", ".exs"),
        _language("elm", ".elm"),
        _replace(_language("emacs_lisp", ".el"), tree_sitter_name="elisp"),
        _replace(_language("erlang", ".erl", ".hrl"), uppercase_constants=False),
        _language("fish", ".fish"),
        _language("fsharp", ".fs", ".fsi", ".fsx"),
        _language("gdscript", ".gd"),
        _replace(
            _language("fortran", ".f", ".for", ".f90", ".f95", ".f03", ".f08"),
            uppercase_constants=False,
        ),
        _language("glsl", ".glsl", ".vert", ".frag", ".geom", ".tesc", ".tese", ".comp"),
        _language("gleam", ".gleam"),
        _replace(
            _language("go", ".go"),
            file_scoped_container_types=("package_clause",),
            reference_usage_kinds=("invocation",),
            call_usage_kinds=("invocation",),
            reference_limitations=(
                "package-local-calls",
                "cross-file-tests",
                "unindexed-package-members",
                "simple-local-receivers",
                "build-constraints",
            ),
        ),
        _language("groovy", ".groovy", ".gradle", ".gvy", ".gy"),
        _language("haxe", ".hx"),
        _language("haskell", ".hs", ".lhs"),
        _language("hlsl", ".hlsl", ".fx", ".fxh"),
        _language("java", ".java"),
        _replace(
            _language("javascript", ".js", ".jsx", ".mjs", ".cjs"),
            # The query captures only call syntax, so both advertised kinds prove a call;
            # every other reference stays an advertised limitation, not a neutral kind.
            reference_usage_kinds=("invocation", "object-creation"),
            call_usage_kinds=("invocation", "object-creation"),
            reference_limitations=(
                "dynamic-dispatch",
                "member-call-receiver-types",
                "import-alias-relations",
                "local-variables",
                "configuration-strings",
                "non-call-references",
            ),
        ),
        _language("julia", ".jl"),
        _language("kotlin", ".kt", ".kts"),
        _language("less", ".less"),
        _language("lua", ".lua"),
        _language("luau", ".luau"),
        _language("matlab", ".m"),
        _language("nim", ".nim", ".nims"),
        _language("nushell", ".nu"),
        _language("objc", ".mm"),
        _language("ocaml", ".ml", ".mli"),
        _replace(_language("perl", ".pl", ".pm", ".t"), name_separator="::"),
        _replace(_language("pascal", ".pas", ".pp"), uppercase_constants=False),
        _replace(_language("php", ".php"), name_separator="\\"),
        _language("powershell", ".ps1", ".psm1", ".psd1"),
        _language("purescript", ".purs"),
        _replace(
            _language("python", ".py"),
            reference_usage_kinds=("invocation", "base-type", "decorator"),
            # A base list is a declaration position, and a bare decorator name sits in one
            # too; both are reported neutrally with their usage kind rather than as calls.
            call_usage_kinds=("invocation",),
            reference_limitations=(
                "inherited-members",
                "union-return-types",
                "cross-file-factory-returns",
                "dynamic-receivers",
                "import-scope-narrowing",
                "unindexed-import-shadows",
            ),
            reference_syntax=PYTHON_REFERENCE_SYNTAX,
        ),
        _language("r", ".r"),
        _language("rescript", ".res", ".resi"),
        _replace(_language("ruby", ".rb"), name_separator="::"),
        _replace(
            _language("rust", ".rs"),
            # The query captures method syntax x.f(), never field access or (x.f)().
            external_non_target_kinds=("field",),
            signature_prefix_field="attributes",
            reference_usage_kinds=("invocation", "macro-argument"),
            call_usage_kinds=("invocation",),
            reference_limitations=(
                "same-module-functions-only",
                "receiver-dispatch",
                "macros",
                "cfg",
            ),
            name_separator="::",
        ),
        _language("scala", ".scala", ".sc"),
        _language("scss", ".scss"),
        _language("smalltalk", ".st"),
        _replace(_language("sql", ".sql"), uppercase_constants=False),
        _language("svelte", ".svelte"),
        _language("swift", ".swift"),
        _replace(
            _language("typescript", ".ts", ".mts", ".cts"),
            # The query captures only call syntax, so both advertised kinds prove a call;
            # every other reference stays an advertised limitation, not a neutral kind.
            reference_usage_kinds=("invocation", "object-creation"),
            call_usage_kinds=("invocation", "object-creation"),
            reference_limitations=(
                "dynamic-dispatch",
                "member-call-receiver-types",
                "import-alias-relations",
                "local-variables",
                "configuration-strings",
                "non-call-references",
            ),
        ),
        _replace(_language("verilog", ".v", ".vh", ".verilog"), uppercase_constants=False),
        _replace(_language("vhdl", ".vhd", ".vhdl"), uppercase_constants=False),
        _replace(_language("vimscript", ".vim"), tree_sitter_name="vim"),
        _replace(
            _language("tsx", ".tsx"),
            query_dir="typescript",
            # TSX shares the TypeScript queries, so it advertises the same coverage.
            reference_usage_kinds=("invocation", "object-creation"),
            call_usage_kinds=("invocation", "object-creation"),
            reference_limitations=(
                "dynamic-dispatch",
                "member-call-receiver-types",
                "import-alias-relations",
                "local-variables",
                "configuration-strings",
                "non-call-references",
            ),
        ),
        _language("vue", ".vue"),
        _language("wgsl", ".wgsl"),
        _language("zig", ".zig"),
        _language("zsh", ".zsh"),
    )
}


# Contested extensions are assigned to exactly one language until content-aware
# detection exists: .m -> matlab (objc claims only .mm), .h -> c (not cpp),
# .v -> verilog (not coq). Losing languages must not list the extension.
def _build_extension_map(languages: Iterable[LanguageSpec]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for language in languages:
        for extension in language.extensions:
            claimed_by = mapping.get(extension)
            if claimed_by is not None:
                msg = f"Extension {extension!r} claimed by both {claimed_by!r} and {language.id!r}"
                raise ValueError(msg)
            mapping[extension] = language.id
    return mapping


_EXTENSION_TO_LANGUAGE = _build_extension_map(LANGUAGES.values())

# Compound-suffix conventions checked before plain extension lookup.
_FILENAME_SUFFIX_TO_LANGUAGE = {
    ".component.html": "angular_template",
}


def detect_language(path: Path) -> str | None:
    """Return the normalized language id for a file path when supported."""
    name = path.name.lower()
    for suffix, language_id in _FILENAME_SUFFIX_TO_LANGUAGE.items():
        if name.endswith(suffix) and len(name) > len(suffix):
            return language_id
    return _EXTENSION_TO_LANGUAGE.get(path.suffix.lower())


def to_treesitter_name(language: str) -> str:
    """Return the tree-sitter language name for a normalized language id."""
    try:
        return LANGUAGES[language].tree_sitter_name
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def tree_sitter_language_names() -> tuple[str, ...]:
    """Return the deduplicated parser names required by the language registry."""
    return tuple(sorted({spec.tree_sitter_name for spec in LANGUAGES.values()}))


# Shared declaration pools allow name matching across related source languages.
# Membership alone never upgrades a reference to a trusted call.
_RESOLUTION_LANGUAGES = {
    language: group
    for group in (
        ("javascript", "typescript", "tsx"),
        ("c", "cpp", "cuda", "objc"),
        ("csharp", "fsharp"),
        ("java", "kotlin", "scala", "groovy"),
    )
    for language in group
}


def resolution_languages(language: str) -> tuple[str, ...]:
    """Languages whose declarations may compete for a reference in this file."""
    return _RESOLUTION_LANGUAGES.get(language, (language,))


def name_separator(language: str) -> str:
    """Return the qualified-name separator for a normalized language id."""
    try:
        return LANGUAGES[language].name_separator
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def uses_uppercase_constants(language: str) -> bool:
    """Return whether ALL-CAPS variables denote constants in this language."""
    try:
        return LANGUAGES[language].uppercase_constants
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def query_dir(language: str) -> str:
    """Return the query directory name for a normalized language id."""
    try:
        return LANGUAGES[language].query_dir
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def reference_extraction(language: str) -> ReferenceExtraction:
    """Return the advertised reference-extraction coverage for a language id."""
    try:
        return LANGUAGES[language].reference_extraction
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def reference_usage_kinds(language: str) -> tuple[str, ...]:
    """Return the usage-kind ids covered by a language's reference query."""
    try:
        return LANGUAGES[language].reference_usage_kinds
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def call_usage_kinds(language: str) -> tuple[str, ...]:
    """Return the usage-kind ids that prove a call site in a language."""
    try:
        return LANGUAGES[language].call_usage_kinds
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def is_call_usage(language: str | None, usage_kind: str | None) -> bool:
    """Report whether a stored usage kind proves a call at a site in this language.

    The single place where usage-kind vocabulary becomes call semantics. An unknown
    language, an unlabelled site, or a language advertising no call kinds is never a
    call: absence of evidence is not evidence of a call.
    """
    if language is None or usage_kind is None:
        return False
    spec = LANGUAGES.get(language)
    return spec is not None and usage_kind in spec.call_usage_kinds


def reference_limitations(language: str) -> tuple[str, ...]:
    """Return the known reference-extraction gaps for a language id."""
    try:
        return LANGUAGES[language].reference_limitations
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def reference_syntax(language: str) -> ReferenceSyntax | None:
    """Return the structural-resolution grammar facts for a language id, if any."""
    try:
        return LANGUAGES[language].reference_syntax
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc


def file_scoped_container_types(language: str) -> tuple[str, ...]:
    """Return declaration node types that scope the remainder of their parent."""
    try:
        return LANGUAGES[language].file_scoped_container_types
    except KeyError as exc:
        msg = f"Unsupported language: {language}"
        raise ValueError(msg) from exc
