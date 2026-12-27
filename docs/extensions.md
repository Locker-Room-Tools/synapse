---
title: Extending Synapse
description: Choose the right source files and tests for a language query, a semantic provider or an agent adapter in Synapse 0.9.3.
---
# Extending Synapse

Choose the change by the result you need. These are source changes in
Synapse 0.9.3. The server has no runtime registration API for them.

| What is missing? | Start here | What stays unchanged |
| --- | --- | --- |
| A declaration or use in an indexed file | [Language structure](#language-structure) | Compiler selection and client configuration |
| The implementation selected by a particular build | [Semantic provider](#semantic-provider) | Ordinary structural navigation |
| A client that can launch Synapse and find its instructions | [Agent adapter](#agent-adapter) | Parsing, path verification and MCP tool signatures |

Run the examples from the checkout root in the development environment
with the Bash, Go and Rust grammars installed. Use `synapse grammars install`
to prepare missing grammars. The examples exercise existing integrations
without changing your agent configuration.

## Language structure

For an existing language, start with the query that missed the syntax.
For a new language, add a `_language("id", ".ext")` entry to `LANGUAGES` in
[`core/languages/registry.py`](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/languages/registry.py#L277-L291).
The Bash entry maps `.sh`, `.bash` and `.bats` to the Bash grammar and
sets `query_dir="bash"`. The grammar installer reads this registry.

Supply two nonempty files under `src/synapse/queries/<query_dir>/`, or
reuse a compatible pair. Here are the two patterns that distinguish
a Bash function definition from a command using its name.

```scheme
; symbols.scm
(function_definition
  name: (word) @name) @definition.function

; references.scm
(command
  name: (command_name) @reference)
```

The [symbol query](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/queries/bash/symbols.scm#L1-L2)
names the declaration. The [reference query](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/queries/bash/references.scm#L1-L2)
records a use. A bare `@reference` supplies no call kind. Leave
`call_usage_kinds` empty unless a specific capture proves a call.
Keep name resolution out of the parser.

```sh
python -m pytest -q tests/core/languages/test_registry.py \
  tests/core/languages/test_queries.py \
  tests/core/indexing/test_parser.py::test_parse_file_extracts_bash_symbols
```

For a new entry, test extension detection and collisions, query loading
and a small source sample. The [Bash fixture](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/indexing/test_parser.py#L59-L78)
checks both the `helper` declaration and its use in `main`. Include a
non-call use if you add call kinds. See the [language checklist](https://github.com/Locker-Room-Tools/synapse/blob/main/CONTRIBUTING.md#adding-a-language)
for the parser test tiers.

## Semantic provider

If the index already locates a use but the answer depends on the active
build, start with one position in the [provider onboarding example](provider-onboarding.md).
A definition can be useful before you have enough evidence for a path.

Follow the Go integration from producer to host.

1. Implement the analyzer boundary in `src/synapse/core/semantics/` and
   export it through the package. [GoProducer.export](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/semantics/go.py#L28-L51)
   checks captured inputs and delegates to a local helper. Only add a
   helper under `backends/` if the language tool needs one.
2. For verified paths, connect the producer in
   [`core/watch/project.py`](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/core/watch/project.py).
   After trust, manifest and tool checks, the Go factory supplies
   `path_languages=("go",)`, an input capture function and
   `produce=GoProducer(helper, describe=True, sdk=sdk).export` to
   `SemanticWorkspace`. The bound method returns facts and selected files.
   Preserve unknown membership when the analyzer cannot establish it.
3. Reuse shared [evidence admission](https://github.com/Locker-Room-Tools/synapse/blob/main/docs/adrs/0003-admission.md)
   and the [provider lifecycle](provider-lifecycle.md). Keep build logic
   out of the structural watcher and MCP handlers.

```sh
python -m pytest -q tests/core/semantics/test_go.py \
  tests/core/watch/test_project.py::test_only_exact_host_root_and_external_helper \
  tests/core/navigation/test_backend_path.py::test_live_path_preserves_structure_and_budget \
  tests/core/navigation/test_backend_path.py::test_no_fallback_through_excluded_hop
```

These tests use simulated exports. The [Go tests](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/semantics/test_go.py#L55-L88)
distinguish a function from a same-named package and reject an interface
declaration as a call. The [shared path fixture](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/core/navigation/test_backend_path.py#L62-L90)
uses Rust source and a test producer to exercise publication and traversal.
Add equivalent producer and selection tests for the new language, then
verify one real call and a negative control with its toolchain before
claiming support.

## Agent adapter

For a client that uses an existing configuration format, add one
`AgentAdapter` to `ADAPTERS` in
[`cli/adapters/registry.py`](https://github.com/Locker-Room-Tools/synapse/blob/main/src/synapse/cli/adapters/registry.py#L434-L446).
The `copilot-vscode` entry sets `project=".vscode/mcp.json"`,
`key_path=("servers",)` and `extra_fields=(("type", "stdio"),)` on its
JSON mapping target. It also declares project instructions and a skill.
Leave unsupported user paths and hooks unset.

```sh
synapse mcp install copilot-vscode --scope project --dry-run --print
python -m pytest -q tests/cli/test_adapter_matrix.py::test_matrix_covers_every_adapter
python -m pytest -q tests/cli/test_adapter_matrix.py -k copilot-vscode
```

Check the preview for `servers.synapse.type` equal to `stdio` and arguments
that launch `serve` for the workspace. The executable path can vary.
In [the adapter matrix](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/cli/test_adapter_matrix.py#L210-L217),
write the expected paths and serialized entry independently of the
registry. Test repeat installation, preservation of unrelated settings
and uninstall. If the client shares a skill directory, test removal
[with another adapter still installed](https://github.com/Locker-Room-Tools/synapse/blob/main/tests/cli/test_adapter_cli.py#L148-L173).

Only a client that can accept a nonblocking hint needs a hook. For a new
wire format, pair the registry's `HookTarget` with a codec in
`src/synapse/cli/hooks/codecs.py` and cover it in `tests/cli/test_hooks.py`.
Document supported scopes in the [agent table](installation.md#supported-agents).

## Release boundary

By default, the server selects one eligible project. Hosts can explicitly
[approve TypeScript with Go or Rust](installation.md#typescript-with-go-or-rust-in-one-server).
Pending paths return immediately. [ADR 0004](https://github.com/Locker-Room-Tools/synapse/blob/main/docs/adrs/0004-path-wait.md)
describes a proposed wait policy.
