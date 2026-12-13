; A path or import stays neutral until its file module chain is checked.
; Constructors, receiver dispatch, macros and literals stay neutral.
(call_expression function: (identifier) @reference.invocation @dispatch.local_function)
(call_expression function: (generic_function
  function: (identifier) @reference.invocation @dispatch.local_function))
(call_expression function:
  [(field_expression field: (field_identifier) @reference @dispatch.external)
   (scoped_identifier name: (identifier) @reference @dispatch.external)])
(call_expression function: (generic_function function:
  [(field_expression field: (field_identifier) @reference @dispatch.external)
   (scoped_identifier name: (identifier) @reference @dispatch.external)]))
(macro_invocation macro: (identifier) @reference @dispatch.external)
(macro_invocation macro: (scoped_identifier name: (identifier) @reference @dispatch.external))
(struct_expression name: (type_identifier) @reference @dispatch.external)

; A macro can discard or rewrite its input. Preserve only a path-shaped
; argument as neutral evidence. Anchors alone skip anonymous punctuation.
((macro_invocation
   macro: (_) @_macro
   (token_tree
      . ([(identifier) (crate) (super) (self)] . "::")* .
      (identifier) @reference.macro_argument @dispatch.external
      . (token_tree "(") .) @_args)
 (#not-match? @_macro "(^|::)(cfg|stringify|concat|quote)$")
 (#match? @_args "^[(][ \t\n]*([a-zA-Z0-9_]+::)*[a-zA-Z0-9_]+[ \t\n]*[(]"))

; Whole patterns also cover destructuring, raw identifiers and nested names.
(parameter pattern: (_) @shadow)
(let_declaration pattern: (_) @shadow)
(let_condition pattern: (_) @shadow)
(for_expression pattern: (_) @shadow)
(match_arm pattern: (_) @shadow)
(const_parameter name: (_) @shadow)
(closure_expression) @indirect
(block (function_item name: (identifier) @shadow.outer) @indirect)
(block [(const_item) (static_item)] @indirect)
(async_block) @indirect
(block (struct_item name: (type_identifier) @shadow))
(block (const_item name: (identifier) @shadow))
(block (static_item name: (identifier) @shadow))
(use_declaration argument: (_) @shadow)
(block (use_declaration) @barrier)
(block (expression_statement (macro_invocation) @barrier))
(block (macro_invocation) @barrier)
; Allow these built-in hints without weakening other guards. Any other
; attribute on the same item still blocks the proof.
((function_item attributes: (attributes (attribute_item) @_attr)) @attributed
 (#not-eq? @_attr "#[inline]")
 (#not-eq? @_attr "#[inline(always)]")
 (#not-eq? @_attr "#[inline(never)]"))

; A relative module prefix can also denote a local type or generic parameter.
(block [(mod_item) (type_item) (enum_item) (union_item) (trait_item)] @module.barrier)
(type_parameter name: (_) @module.shadow)
