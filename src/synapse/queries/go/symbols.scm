(package_clause
  (package_identifier) @name) @definition.package

(import_spec
  path: [(interpreted_string_literal) (raw_string_literal)] @name) @definition.import

(function_declaration
  name: (identifier) @name) @definition.function

(method_declaration
  receiver: (parameter_list (parameter_declaration type: (_) @owner.base))
  name: (field_identifier) @name) @definition.method

(method_elem name: (field_identifier) @name) @definition.method

(type_spec name: (type_identifier) @name type: (struct_type)) @definition.struct
(type_spec name: (type_identifier) @name type: (interface_type)) @definition.interface
(type_alias name: (type_identifier) @name) @definition.type
((type_spec name: (type_identifier) @name type: (_) @underlying) @definition.type
  (#not-match? @underlying "^(struct|interface)\\b"))

(field_declaration name: (field_identifier) @name) @definition.field

(source_file
  (const_declaration
    (const_spec name: (identifier) @name) @definition.constant))

(source_file
  (var_declaration
    (var_spec name: (identifier) @name) @definition.variable))

(source_file
  (var_declaration
    (var_spec_list
      (var_spec name: (identifier) @name) @definition.variable)))
