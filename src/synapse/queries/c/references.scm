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

; A modifier may be parsed as a stray identifier in a return type or
; directly before a pointer. Verify the whole error span in the resolver.
(translation_unit
  (function_definition
    type: [(primitive_type) (type_identifier)] @return_word
    . (ERROR (identifier) @extra_word) @header_gap
    . declarator: (_)))
(translation_unit
  (function_definition
    declarator: (pointer_declarator
      (ERROR (identifier) @extra_word) @header_gap
      . declarator: (function_declarator))))
[
  (declaration type: (_) . (ERROR (identifier) @extra_word) @pointer_gap
    . declarator: (pointer_declarator))
  (type_descriptor type: (_) . (ERROR (identifier) @extra_word) @pointer_gap
    . declarator: (abstract_pointer_declarator))
  (parameter_declaration type: (_) . (ERROR (identifier) @extra_word) @pointer_gap
    . declarator: (pointer_declarator))
]
