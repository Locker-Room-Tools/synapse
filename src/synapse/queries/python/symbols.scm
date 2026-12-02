(class_definition
  name: (identifier) @name) @definition.class

((function_definition
  name: (identifier) @name) @definition.function
  (#nearest-ancestor-is? @definition.function "module" "class_definition" "function_definition"))

((function_definition
  name: (identifier) @name) @definition.method
  (#nearest-ancestor-is? @definition.method "class_definition" "function_definition"))

(module
  (assignment
    left: (identifier) @name) @definition.variable)

; Control-flow suites share the surrounding scope, even when nested.
((block
  (assignment
    left: (identifier) @name) @definition.variable)
  (#nearest-ancestor-is? @definition.variable "module" "class_definition" "function_definition"))

((block
  (assignment
    left: (identifier) @name) @definition.field)
  (#nearest-ancestor-is? @definition.field "class_definition" "function_definition"))

(import_statement
  name: (_) @name) @definition.import

(import_from_statement
  module_name: (_) @name) @definition.import