(preproc_include
  path: (_) @name) @definition.import

(preproc_def
  name: (identifier) @name) @definition.constant

(type_definition
  declarator: (type_identifier) @name) @definition.type

([
  (struct_specifier name: (type_identifier) @name
    body: (field_declaration_list "}" @_end)) @definition.struct
  (union_specifier name: (type_identifier) @name
    body: (field_declaration_list "}" @_end)) @definition.struct
  (enum_specifier name: (type_identifier) @name
    body: (enumerator_list "}" @_end)) @definition.enum
]
  (#eq? @_end "}"))

; A forward tag stands alone before a real semicolon, outside a type field.
((_
   [
     (struct_specifier name: (type_identifier) @name !body) @definition.struct
     (union_specifier name: (type_identifier) @name !body) @definition.struct
     (enum_specifier name: (type_identifier) @name !body) @definition.enum
   ] . (comment)* . ";" @_end)
  (#eq? @_end ";")
  (#nearest-ancestor-is? @name "translation_unit" "field_declaration" "ERROR"))

; Follow only the defining declarator. Parameters may themselves declare callbacks.
((function_definition
  declarator: [
    (function_declarator declarator: [
      (identifier) @name
      (parenthesized_declarator (identifier) @name)
      ; A function returning a pointer to a function.
      (parenthesized_declarator
        (pointer_declarator declarator: [
          (function_declarator declarator: (identifier) @name)
          (pointer_declarator declarator: (function_declarator declarator: (identifier) @name))
        ]))
    ])
    (parenthesized_declarator (function_declarator declarator: (identifier) @name))
    (pointer_declarator declarator: [
      (function_declarator declarator: [
        (identifier) @name
        (parenthesized_declarator (identifier) @name)
        (parenthesized_declarator
          (pointer_declarator declarator: (function_declarator declarator: (identifier) @name)))
      ])
      (pointer_declarator declarator: [
        (function_declarator declarator: (identifier) @name)
        (pointer_declarator declarator: (function_declarator declarator: (identifier) @name))
      ])
    ])
    ; A function returning a pointer to an array.
    (array_declarator declarator: (parenthesized_declarator
      (pointer_declarator declarator: (function_declarator declarator: (identifier) @name))))
  ]
  body: (compound_statement "}" @_end)) @definition.function
  ; Preprocessor recovery can parse "else if" as a function named "if".
  (#not-match? @name "^(if|for|while|switch)?$")
  (#eq? @_end "}"))

(field_declaration
  declarator: (field_identifier) @name) @definition.field

(translation_unit
  (declaration
    declarator: (init_declarator
      declarator: (identifier) @name)) @definition.variable)

; A conditional inside an expression can consume subsequent functions.
(translation_unit (ERROR) @recover.conditional)
