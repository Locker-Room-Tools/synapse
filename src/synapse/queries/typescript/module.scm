; Only direct program declarations and named ESM imports can supply a binding.
(program (function_declaration) @local)
(program (export_statement declaration: (function_declaration) @exported))
(program (import_statement
  (import_clause (named_imports (import_specifier !alias name: (identifier) @imported)))
  source: (string)))

; Parameters shadow calls in their own region. Other bindings and writes
; anywhere in this file conservatively veto the name. An overload
; signature has no executable body and does not introduce another implementation.
(function_declaration name: (_) @binding)
(generator_function_declaration name: (_) @binding)
(function_expression name: (_) @binding)
(generator_function name: (_) @binding)
(class_declaration name: (_) @binding)
(abstract_class_declaration name: (_) @binding)
(class name: (_) @binding)
(enum_declaration name: (_) @binding)
(internal_module name: (_) @binding)
(import_specifier !alias name: (_) @binding)
(import_specifier alias: (_) @binding)
(import_clause (identifier) @binding)
(namespace_import (identifier) @binding)
(import_require_clause (identifier) @binding)
(import_alias (identifier) @binding)
(variable_declarator name: (_) @binding)
(required_parameter pattern: (_) @parameter)
(optional_parameter pattern: (_) @parameter)
(arrow_function parameter: (_) @parameter)
(catch_clause parameter: (_) @binding)
(for_in_statement left: (_) @binding)
(assignment_expression left: (_) @binding)
(augmented_assignment_expression left: (_) @binding)
(update_expression argument: (_) @binding)
(ambient_declaration (function_signature name: (_) @binding))
(call_expression function: (identifier) @call)
(with_statement) @unsafe
