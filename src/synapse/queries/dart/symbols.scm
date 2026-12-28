(class_definition
  name: (identifier) @name) @definition.class
(mixin_declaration
  (identifier) @name) @definition.class
(enum_declaration
  name: (identifier) @name) @definition.enum
; Dart stores bodies beside their signatures. Keep the signature as the declaration.
(program
  (function_signature name: (identifier) @name) @definition.function
  . (comment)* . (function_body)? @range.end)
(lambda_expression
  (function_signature name: (identifier) @name) @definition.function
  body: (function_body) @range.end)
(declaration
  (function_signature name: (identifier) @name) @definition.method)
((method_signature
  (function_signature name: (identifier) @name)) @definition.method
  . (comment)* . (function_body)? @range.end)
