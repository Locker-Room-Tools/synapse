([
  (source_file
    (variable_declaration
      ["var" "const"] . (identifier) @name
      "=" [
        (builtin_function)
        (field_expression)
        (call_expression)
        (index_expression)
        (struct_initializer)
        (null_coercion_expression)
        (dereference_expression)
      ] @initializer) @definition.import)
  (_ ["struct" "union" "enum" "opaque"]
    (variable_declaration
      ["var" "const"] . (identifier) @name
      "=" [
        (builtin_function)
        (field_expression)
        (call_expression)
        (index_expression)
        (struct_initializer)
        (null_coercion_expression)
        (dereference_expression)
      ] @initializer) @definition.import)
]
  (#match? @initializer "^@import\\b"))

[
  (source_file
    (variable_declaration
      ["var" "const"] . (identifier) @name
      "=" (struct_declaration)) @definition.struct)
  (_ ["struct" "union" "enum" "opaque"]
    (variable_declaration
      ["var" "const"] . (identifier) @name
      "=" (struct_declaration)) @definition.struct)
]

((container_field name: (identifier) @name) @definition.field
  (#not-eq? @name ""))

(_ ["struct" "union" "enum" "opaque"]
  (function_declaration name: (identifier) @name) @definition.method)

(source_file
  (function_declaration name: (identifier) @name) @definition.function)
