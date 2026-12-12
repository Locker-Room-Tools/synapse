; A bare callee needs an earlier, unconditional definition in this file.
(call_expression function: (identifier) @reference.invocation @dispatch.ordered_function)
(call_expression function: (field_expression field: (field_identifier) @reference @dispatch.external))
(translation_unit (function_definition) @top_function)

; Preprocessing is textual, even inside a function body.
(preproc_def name: (identifier) @macro_name)
(preproc_function_def name: (identifier) @macro_name)
[(preproc_include) (preproc_call)] @reset

; Check the binding side only, never the initializer that may call it.
(parameter_declaration declarator: (_) @shadow)
(parameter_list (identifier) @shadow)
(init_declarator declarator: (_) @shadow)
(declaration declarator: [
  (identifier) (pointer_declarator) (array_declarator)
  (function_declarator declarator: (parenthesized_declarator))
  (parenthesized_declarator) (attributed_declarator)
] @shadow)
(compound_statement (function_definition) @barrier)

; Arguments may belong to a macro. Unevaluated and conditional sites stay neutral.
[(argument_list) (preproc_if) (preproc_ifdef)
 (sizeof_expression) (alignof_expression) (generic_expression)
 (type_descriptor) (attribute_specifier) (function_declarator)] @indirect
