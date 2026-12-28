"""Versioned identity of the index storage and persistence contracts.

`SCHEMA_VERSION` describes the shape of the database file. `INDEX_WRITER_CONTRACT_VERSION`
describes the invariants a *writer process* promises to maintain on every incremental
write; bump it whenever those invariants change, even when the schema does not.

The writer contract is a declared integer rather than a fingerprint over the write path:
a fingerprint would also change on comments, formatting, and editable-versus-wheel
packaging, forcing daemon restarts and rebuilds for changes that alter no invariant, and
nobody could read a diff and say why. A package version is not usable either, since two
development builds share one version while implementing different contracts.

Contract 45 invariants:
  - shared writers use the same reference extraction rules as the registering client;
  - Go generic reference sites survive incremental file replacement;
  - Go range variables track the slice element type of a direct method result;
  - Rust field calls require concrete types and by-value receiver evidence;
  - C# tracks enclosing static members and partial-class property overload evidence;
  - every persisted symbol row carries `symbol_handle(symbol.id)`, written in the same
    statement as the symbol itself;
  - replacement is atomic and preserves matching declarations in file order;
  - updates to locations and signatures alone do not rewrite full-text postings;
  - persisted handles are unique across the symbol table;
  - source directories named venv are eligible unless excluded by a rule or marked
    as virtual environments by pyvenv.cfg;
  - C function symbols exclude parser-recovered declarations named if;
  - a workspace index excludes nested Git linked worktrees;
  - Python module bindings include assignments in control-flow suites, with distinct
    identities for repeated declarations on the same line;
  - Python module functions and class methods include definitions inside control-flow suites;
  - parsing and fingerprinting use the same process-local snapshot of packaged queries;
  - C# extraction preserves declarations after interpolated verbatim strings ending
    in an escaped quote;
  - Python class fields include assignments in class-level control-flow suites;
  - exported class spans include leading export decorators while their IDs retain the
    declaration line;
  - Zig declarations and references use the 1.28 grammar pack's syntax tree;
  - JavaScript and TypeScript member calls on external receivers cannot acquire a
    recursive edge from their enclosing method name;
  - bare Python calls in methods cannot use the enclosing class for scope narrowing
    or acquire a recursive edge solely from the enclosing method name;
  - files retain indirect resolution inputs, including failed receiver lookups,
    in the same transaction as the reference sites that consulted them;
  - Python import proofs track consulted modules, including absent paths, in the same
    transaction as symbol and reference updates;
  - Python call facts include bare calls to unshadowed module functions and track
    mutations that can invalidate their scope proofs;
  - TypeScript direct calls track module bindings and competing relative import paths;
  - TypeScript bare calls use block-scoped function declarations, never member narrowing;
  - TypeScript super calls can follow two local or imported bases and track consulted paths;
  - TypeScript named and super calls persist consulted paths and, when complete,
    a fingerprint of exported function and class bindings for every target;
  - TypeScript module fingerprints can record missing targets verified absent on disk;
  - imported base calls retain their explicit super qualifier for watch invalidation;
  - C tags exclude type uses and supported pointer-returning definitions are indexed;
  - resolution uses the same language groups for full builds and incremental edits;
  - C# object creation cannot resolve to a property, field, variable, constant or method;
  - C# method calls check receiver and signature evidence on full and incremental writes;
  - C# local functions, reduced extensions, generic interfaces and explicit constructors
    use lexical, receiver and signature checks with caller invalidation on header changes;
  - Go and Rust qualify method owners and check bare calls against lexical scope;
  - Go package calls track sibling declarations and persist file bindings on directory changes;
  - Go receiver calls track unshadowed selectors, owner types and direct package methods;
  - Go typed parameters and locals can prove method receivers within lexical scope;
  - Go package receiver proofs include factory result types and their dependencies;
  - C# imported extensions and foreach bindings respect import and scope evidence;
  - Rust module calls track file dependencies and nested functions own their references;
  - Go receiver calls accept single local bindings from simple type assertions;
  - Rust skips unreachable import prefixes and tracks cross-file associated functions;
  - C# static overloads and sequence extensions depend on current declaration headers;
  - Go field selectors track direct field types and method dependencies across package edits;
  - Rust inherent methods check compatible implementation headers and module aliases;
  - C# indexed string receivers track the declaring field, property and their types;
  - Go receiver chains include direct method results and track both method bindings;
  - Rust checks inherent self calls and dependencies through explicit public re-exports;
  - C# scalar extension proofs require explicit receiver types and check competing members;
  - Rust inline hints alone do not block otherwise proven same-file calls;
  - path-shaped Rust macro arguments carry neutral evidence only;
  - Rust untyped external dispatch cannot resolve to a field by unique name;
  - Rust signatures skip outer docs and attributes but source ranges retain them;
  - C call evidence requires ordered same-file definitions and syntax guards;
  - C modifier checks and conditional recovery preserve the original source ranges;
  - Dart new expressions use the grammar's type_identifier node;
  - Python import proofs track registration decorators and literal attribute patches;
  - Python from-imports track package submodules and dotted patch targets;
  - literal top-level sys.modules test patches veto matching import proofs;
  - Dart functions and methods include adjacent bodies without duplicate declarations.
"""

SCHEMA_VERSION = 8
INDEX_WRITER_CONTRACT_VERSION = 45
