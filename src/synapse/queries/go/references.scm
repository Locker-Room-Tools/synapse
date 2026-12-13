; Package functions can disambiguate bare calls from conversions or function values.
(import_spec !name path: (_) @package.import)
(source_file (const_declaration (const_spec (identifier) @package.constant)))
(call_expression function: (identifier) @reference.invocation @dispatch.local_function)
(call_expression function: (selector_expression field: (field_identifier) @reference @dispatch.external))
(composite_literal type: (type_identifier) @reference @dispatch.external)

; A binding anywhere in the caller conservatively blocks the whole caller.
(parameter_declaration name: (identifier) @shadow)
(variadic_parameter_declaration name: (identifier) @shadow)
(type_parameter_declaration name: (identifier) @shadow)
(method_declaration receiver: (parameter_list (parameter_declaration type: (_) @shadow)))
(short_var_declaration left: (expression_list (identifier) @shadow))
(range_clause left: (expression_list (identifier) @shadow))
(receive_statement left: (expression_list (identifier) @shadow))
(type_switch_statement alias: (expression_list (identifier) @shadow))
(var_spec name: (identifier) @shadow)
(const_spec name: (identifier) @shadow)
(type_spec name: (type_identifier) @shadow)
(type_alias name: (type_identifier) @shadow)
(import_spec name: (package_identifier) @shadow)
(import_spec name: (dot) @barrier)
(func_literal) @indirect
