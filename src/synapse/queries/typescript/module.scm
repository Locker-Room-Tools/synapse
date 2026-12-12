; Match declarations at their lexical boundary. Only direct exports can cross files.
(program (function_declaration) @local)
(statement_block (function_declaration) @nested)
(program (export_statement declaration: (function_declaration) @exported))
(program (import_statement
  (import_clause (named_imports (import_specifier !alias name: (identifier) @imported)))
  source: (string)))

; Block declarations and parameters shadow calls in their own region.
; Other bindings and writes veto the name across the file. An overload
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
(statement_block
  (lexical_declaration (variable_declarator name: (_) @block_binding)))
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

; A duplicate named export blocks an otherwise direct class binding.
(program (export_statement declaration: [(class_declaration) (abstract_class_declaration)] @exported_class))
(program (export_statement (export_clause (export_specifier !alias name: (_) @export_name))))
(program (export_statement (export_clause (export_specifier alias: (_) @export_name))))
(program (export_statement (namespace_export (identifier) @export_name)))

; Keep the property offset aligned with the invocation in references.scm.
(call_expression function: (member_expression
  object: (super) property: (property_identifier) @super_call))
(unary_expression operator: "delete" argument: (_) @deleted)

; These built-ins can replace a method or change its lookup through the first argument.
((call_expression
  function: (member_expression object: (identifier) @_object property: (property_identifier) @_object_method)
  arguments: (arguments) @mutation_arguments)
 (#eq? @_object "Object")
 (#any-of? @_object_method "assign" "defineProperty" "defineProperties" "setPrototypeOf"))
((call_expression
  function: (member_expression object: (identifier) @_reflect property: (property_identifier) @_reflect_method)
  arguments: (arguments) @mutation_arguments)
 (#eq? @_reflect "Reflect")
 (#any-of? @_reflect_method "defineProperty" "deleteProperty" "set" "setPrototypeOf"))
