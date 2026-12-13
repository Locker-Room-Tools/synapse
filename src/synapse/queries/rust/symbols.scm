(use_declaration
  argument: (_) @name) @definition.import

(mod_item
  name: (identifier) @name) @definition.module

(struct_item
  name: (type_identifier) @name) @definition.struct

(enum_item
  name: (type_identifier) @name) @definition.enum

(union_item
  name: (type_identifier) @name) @definition.struct

(trait_item
  name: (type_identifier) @name) @definition.interface

[(source_file
   [(const_item name: (identifier) @name) @definition.constant
    (type_item name: (type_identifier) @name) @definition.type])
 (block
   [(const_item name: (identifier) @name) @definition.constant
    (type_item name: (type_identifier) @name) @definition.type])
 (mod_item
   body: (declaration_list
     [(const_item name: (identifier) @name) @definition.constant
      (type_item name: (type_identifier) @name) @definition.type]))
 (trait_item
   body: (declaration_list
     [(const_item name: (identifier) @name) @definition.constant
      (type_item name: (type_identifier) @name) @definition.type]))]

(static_item
  name: (identifier) @name) @definition.constant

(impl_item
  trait: (_)? @trait
  type: (_) @owner
  body: (declaration_list
    [(function_item name: (identifier) @name) @definition.method
     (const_item name: (identifier) @name) @definition.constant
     (type_item name: (type_identifier) @name) @definition.type]))

(trait_item
  body: (declaration_list
    [(function_signature_item name: (identifier) @name)
     (function_item name: (identifier) @name)] @definition.method))

(source_file
  (function_item
    name: (identifier) @name) @definition.function)

(mod_item
  body: (declaration_list
    (function_item
      name: (identifier) @name) @definition.function))

(field_declaration
  name: (field_identifier) @name) @definition.field

; A block item owns its own references, even when its calls stay neutral.
(block
  (function_item
    name: (identifier) @name) @definition.function)
