; Package functions can disambiguate bare calls from conversions or function values.
(import_spec !name path: (_) @package.import)
(source_file (const_declaration (const_spec (identifier) @package.constant)))
(call_expression function: (identifier) @reference.invocation @dispatch.local_function)
(call_expression function: (selector_expression field: (field_identifier) @reference @dispatch.external))
(composite_literal type: (type_identifier) @reference @dispatch.external)

; Go instantiations can parse as indexing or conversions. Keep only a neutral
; site for the compiler to bind, including when the callee is parenthesized.
(call_expression function: [
  (index_expression operand: [
    (identifier) @reference @dispatch.external
    (selector_expression field: (field_identifier) @reference @dispatch.external)
  ])
  (parenthesized_expression [
    (index_expression operand: [
      (identifier) @reference @dispatch.external
      (selector_expression field: (field_identifier) @reference @dispatch.external)
    ])
    (type_instantiation_expression type: [
      (type_identifier) @reference @dispatch.external
      (qualified_type name: (type_identifier) @reference @dispatch.external)
    ])
  ])
])
(type_conversion_expression type: [
  (generic_type type: [
    (type_identifier) @reference @dispatch.external
    (qualified_type name: (type_identifier) @reference @dispatch.external)
  ])
  (parenthesized_type (generic_type type: [
    (type_identifier) @reference @dispatch.external
    (qualified_type name: (type_identifier) @reference @dispatch.external)
  ]))
])

; Direct, non-generic receivers have a package type name, optionally behind *.
(source_file (type_declaration (type_spec !type_parameters) @package.owner))
(method_declaration
  receiver: (parameter_list
    (parameter_declaration type: [
      (type_identifier)
      (pointer_type (type_identifier))
    ]))
  result: [
    (type_identifier) @package.method_result
    (pointer_type (type_identifier) @package.method_result)
    (slice_type element: [
      (type_identifier) @package.method_result
      (pointer_type (type_identifier) @package.method_result)
    ]) @package.slice
  ]?) @package.method
(call_expression function: (selector_expression
  operand: (identifier) @package.operand
  field: (field_identifier) @package.selected))

; One named field of a package struct, never an embedded or promoted field.
(source_file (type_declaration (type_spec !type_parameters
  name: (type_identifier) @package.struct
  type: (struct_type (field_declaration_list (field_declaration
    name: (field_identifier) @package.field
    type: (_) @package.field_type))))))
(call_expression function: (selector_expression
  operand: (selector_expression
    operand: (identifier) @package.operand
    field: (field_identifier) @package.via)
  field: (field_identifier) @package.selected))

; Match only the next call on the result of a direct identifier selector.
(call_expression function: (selector_expression
  operand: (call_expression function: (selector_expression
    operand: (identifier)
    field: (field_identifier) @package.first))
  field: (field_identifier) @package.next))

; Only the second newly declared variable receives a slice element.
(range_clause
  left: (expression_list . (identifier) . (identifier) @package.element .)
  ":="
  right: (call_expression function: (selector_expression
    operand: (identifier) @package.range_operand
    field: (field_identifier) @package.range_method)))

; Bare calls use caller-wide vetoes. Receiver calls check enclosing blocks.
(parameter_declaration name: (identifier) @shadow)
(variadic_parameter_declaration name: (identifier) @shadow)
(type_parameter_declaration name: (identifier) @shadow)
(method_declaration receiver: (parameter_list (parameter_declaration type: (_) @shadow)))
(short_var_declaration left: (expression_list (identifier) @shadow))
(range_clause left: (expression_list (identifier) @shadow))
(receive_statement left: (expression_list (identifier) @shadow))
(type_switch_statement alias: (expression_list (identifier) @shadow))
(var_spec name: (identifier) @shadow)
(const_spec (identifier) @shadow)
(type_spec name: (type_identifier) @shadow)
(type_alias name: (type_identifier) @shadow)
(import_spec name: (package_identifier) @shadow)
(import_spec name: (dot) @barrier)
(func_literal) @indirect

; A package variable may infer a single local type from a direct factory call.
(function_declaration !type_parameters
  name: (identifier) @package.factory
  result: [
    (type_identifier) @package.result
    (pointer_type (type_identifier) @package.result)
  ])
(var_spec !type
  value: (expression_list . (call_expression function: (identifier) @package.initializer) .)
) @package.variable
