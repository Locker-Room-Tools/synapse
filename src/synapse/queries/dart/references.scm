; A single dotted pair can be a prefix and type or a type and named
; constructor. Only capture a type when the tree distinguishes them.
(new_expression
  (type_identifier) @reference
  . [(arguments) (type_arguments)])

(new_expression
  (type_identifier)
  . (type_identifier) @reference
  . (identifier))
