---
title: MCP Tools
description: Explore the Synapse MCP tool reference, including repository orientation, symbol inspection, and the full tool profile.
---
# MCP Tools

## Find what a function calls

Suppose you want to find where `sync_records` creates a repository and saves
a record in a Python app. Start with [`synapse_orient`](#synapse_orient) in that
workspace. Send repository names and path fragments as `terms`.

```json
{"terms":["Repository","open_repository","sync_records","save"]}
```

The example reply below shows two of the matches. Decode each row using
`match_fields`. Here `h` is the handle, `f` indexes the zero-based `files`
array, and `l` is the one-based declaration line.

```json
{
  "match_fields": ["h", "n", "k", "f", "l", "m", "t", "in", "ep"],
  "files": ["app/factory.py", "app/store.py", "app/reporting.py"],
  "matches": [
    ["s_UootIVmirWKRFtaxpcQi9Q", "open_repository", "function", 0, 4, "exact", "open_repository", 1, true],
    ["s_l6mHgpD8ITB3Hmd6jz6qYA", "sync_records", "function", 0, 8, "exact", "sync_records"]
  ]
}
```

Call [`synapse_inspect`](#synapse_inspect) with the handles for
`sync_records` and `open_repository`. In your workspace, copy the handles
from your own orientation reply.

```json
{"symbols":["s_l6mHgpD8ITB3Hmd6jz6qYA","s_UootIVmirWKRFtaxpcQi9Q"]}
```

In this reply excerpt, `src` shows the body of `sync_records`.
`callees` locates both calls at `app/factory.py:9` and points to their
declarations. Use [the row headers](#reading-site-rows) to read the stored
resolution, confidence, and usage kind.

```json
{
  "files": ["app/factory.py", "app/store.py", "app/service.py"],
  "group_fields": ["h", "n", "f", "l", "sites", "more"],
  "site_fields": ["f", "l", "res", "conf", "use"],
  "symbols": [{
    "h": "s_l6mHgpD8ITB3Hmd6jz6qYA",
    "n": "sync_records",
    "src": {
      "lines": [8, 9],
      "truncated": false,
      "text": "def sync_records():\n    return open_repository().save('r')"
    },
    "callees": [
      ["s_neRsoGc_TTJ4E3QUOA5tUA", "save", 1, 6, [[0, 9, "exact", "high", "invocation"]]],
      ["s_UootIVmirWKRFtaxpcQi9Q", "open_repository", 0, 4, [[0, 9, "scoped", "medium", "invocation"]]]
    ]
  }]
}
```

### Recover missing evidence

| What you see | What to do |
| --- | --- |
| Orientation reports `unmatched_terms`, `crowded_terms`, or omitted candidates | Retry with a more specific name or a narrower `path_scope`. |
| Inspection reports partial extraction or omitted evidence | Check `coverage` and the relation counts before drawing conclusions. Follow a returned handle or use a relevant [focus](#choosing-an-inspection-focus). Pass [`src.next`](#source-continuation) if the missing lines matter. |
| A trusted definition lookup returns `definition_rejected="no-evidence"` | [Open the saved line](#opening-a-known-line) in the containing symbol. Check the identifier against `window.calls` or the source. If the position is correct, the destination remains unresolved. |

The example inspection returns `payload_complete: true`, yet
`coverage.exhaustive` is false and Python extraction is `partial`. You can
cite the two recorded calls. To investigate another possible caller, check
the language's `call_kinds` and [coverage](#coverage) before making a claim
about callers.

If a batch uses the shortened handle `s_UootIVmirWKRFtaxpcQi`,
`missing` lists that value and `handle_hint` asks for the full
24-character handle. Keep the results for valid selectors. Copy the full
`h` from orientation and retry just the missing symbol.

```json
{"symbols":["s_UootIVmirWKRFtaxpcQi9Q"]}
```

For evidence still missing after a focused follow-up, use an exact-text
search or file read for the specific gap and report whatever remains
unresolved.

## Navigate from the shell

With the [CLI installed](installation.md), run these commands from a repository
root. Install the parsers once with `synapse grammars install`. Navigation
uses the same local index and watcher as MCP. The first call can initialize
the workspace. No agent connection is required.

```sh
synapse orient
synapse orient sync_records --path-scope app --json
```

Omit terms for the repository map or pass up to 12 literal names and paths.
The default root is the nearest Git root, falling back to the current
directory. To select a different root, pass the same `--workspace DIR` to
both commands. Use `--path-scope` to narrow a search within that root.

Select `sync_records` in `app/factory.py` from the example above.
Both commands print indented JSON by default. Use `--json` for one compact
line. This pipeline uses [jq](https://jqlang.org/) to pick the handles.
The CLI accepts one handle per line or a JSON array of strings on stdin.

```sh
matches=$(synapse orient sync_records --json)
printf '%s\n' "$matches" |
  jq -r '.matches[] | select(.file == "app/factory.py" and .name == "sync_records") | .handle' |
  synapse inspect - --json
```

Inspect up to eight handles or stable IDs per request. Pass them as arguments
or use `-` alone to read up to 65,536 characters from stdin. An empty or
oversized batch exits with code 2 and a diagnostic on stderr. Narrow the
search or split the selection before retrying. A valid query exits with
code 0 even if a symbol is missing.

- Use `symbols[].src.text` for source. Pass `src.next` alone to read the next
  slice in `continuations`. To inspect line 9 of a selected function, run
  `synapse inspect "$handle" --line 9 --json` with that function's handle.
- Join callers and callees by non-null `handle`. Each group carries the
  declaration's `file` and `line` when known. Its `sites` describe each use,
  including `resolution`, `confidence` and `usage_kind`. Keep `refs_in` and
  `refs_out` separate from calls. Names can collide or change form between
  commands. For example, `orient` can show `quote` where `inspect` shows
  `App.quote` for the same handle.
- Check `coverage`, `payload_complete`, `missing`, `continuation_rejected`
  and `window_rejected`. A stale source can leave an indexed relation with a
  null use line. `core_budget` describes the compact evidence selected before
  CLI expansion. The expanded JSON can be larger.

To compare two functions in `app/factory.py`, filter the batch before
inspection. Keep the coverage alongside the selected evidence.

```sh
batch=$(synapse orient sync_records open_repository --json)
printf '%s\n' "$batch" |
  jq '[.matches[] | select(.file == "app/factory.py") | .handle]' |
  synapse inspect - --json
```

### Follow a call from the shell

For [Java](#opening-a-saved-java-definition) and
[Kotlin](#opening-a-saved-kotlin-definition), [save the JVM sources](installation.md#save-jvm-sources)
for CLI and plugin use on POSIX, or start an MCP server with explicit source flags. A source window can show the call without a
`window.calls` entry. Use the one-based UTF-8 byte column of the invoked
name in the configured MCP session.

Suppose a restored C# project contains this `App.cs`. The two overloads
make the structural destination of `pick` ambiguous.

```csharp
class App {
    static int pick(int n) => n;
    static int pick(string n) => 0;
    static int quote() => /* café */ pick(7);
}
```

Run the following from the project root. With an installed Roslyn helper
and explicit approval, the last command should return the integer overload
on line 2. The comment contains a multibyte character. Copy the one-based
UTF-8 byte column from `window.calls` instead of counting characters.

```sh
h=$(synapse orient quote --json |
  jq -er '.matches[] | select(.file == "App.cs" and .name == "quote") | .handle') &&
col=$(synapse inspect "$h" --line 4 --json |
  jq -er '(.window // error(.window_rejected)).calls[]?
    | select(.name == "pick") | .column') &&
synapse inspect "$h" --definition "4:$col" --json
```

The `definition` object includes `handle`, `file`, `line`, `source`,
`truncated` and `provider`. Pass its handle to ordinary inspection for more
context. If the same name occurs twice on a line, choose the column for the
intended occurrence. The line and column refer to the current saved file.

A `definition_rejected` result exits with code 0 and leaves the target
unresolved. Ordinary inspection remains available.

- For `untrusted`, check `synapse trust status .`. Project tools can run
  project code. Grant trust with `synapse trust .` only if you accept that
  for this project. Revoke it with `synapse trust revoke .`.
- For `unavailable` or `analysis-failed`, check the selected root, manifest
  and helper with `synapse backend list --workspace .`. For this example
  [install the C# helper](installation.md#detect-projects-and-install-a-helper)
  and restore the project first.
- For `pending`, retry after analysis finishes. After a save or a stale
  result, let the watcher refresh the index, then look up the caller and
  repeat `--line` before using a column.

Only `--definition` requests analysis. With a saved grant on macOS and Linux,
compatible CLI processes can reuse the automatic watcher's last in-memory
result after checking the project inputs. Windows, session grants and
incompatible watcher environments use a local one-shot lookup. Clients
that already compose MCP calls can keep using `synapse_inspect` with
`mode="definition"` where available.

## Tool profiles

`synapse serve --profile default` exposes `synapse_orient` and
`synapse_inspect`. The two schemas stay within an 800-estimated-token
`tools/list` budget. `--profile full` exposes all 19 tools, including the
administrative, configuration, and query tools below. `synapse doctor`
validates the default surface.

## The navigation contract

Both tools return one compact JSON string and reject unknown arguments
before opening the workspace. They normally check [workspace readiness](#workspace-readiness)
and repair the workspace on demand. See [Workspace paths](#workspace-paths)
when selecting a project explicitly.

Use literal repository terms for orientation. Omit `terms` or send an empty
array for a repository map. Inspect 2–3 relevant handles first and follow
relation handles as needed. Handles use `s_` followed by 22 base64url
characters derived from a 128-bit digest of the stable ID. A unique index
rejects collisions. Full-profile tools expose stable IDs, which
`synapse_inspect` also accepts.

`payload_complete` describes the bounded projection. `coverage.scope`
describes what the tool examined. Read both alongside omissions and
language limitations. The evidence supports the agent's interpretation and
may leave parts of the task unresolved.

### `synapse_orient`

**Arguments** — `terms` defaults to null (4–8 suggested, at most 12).
`path_scope` defaults to null and accepts a workspace-relative file or
directory. `workspace_path` defaults to `"."` and `preview` defaults to
`false`. The response budget is 800 estimated tokens.
Core callers can set `OrientRequest.token_budget`.

**Ranking.** Names and paths are retrieved separately. Name signals include
exact names, prefixes and substrings at word starts, including camelCase and
snake_case boundaries. Ranking also uses literal paths, bucketed exact/scoped
incoming references, entrypoints, and repository-map anchors. Production
symbols and files rank ahead of tests and generated code unless tests are
explicitly scoped.

Scope and import exclusion apply before paging. A scope of `app` includes
`app/` and its descendants. Full-profile `synapse_search_symbols` can return
imports. A term containing `/` or `.` can match an exact path, a slash-delimited
suffix, or a substring. A bare word matches an exact path or a whole trailing
component. In packed replies, a case-sensitive qualified-name suffix such
as `Duration.FromTicks` can rank alongside exact names while preserving its
original match label. Exact matches may move to `weak`. If that promotion
cannot preserve them within the row and character limits, ranking keeps the
original order.

A term whose name matches exceed `max(25, searchable declarations / 100)` in
scope appears in `crowded_terms`. It keeps exact names and whole-word matches
such as `session` in `GetUserSessionAsync`. The larger retrieval page is capped
at 200 rows (`coverage.caps.crowded_names`).

**Reply.** `matches` and `weak` are positional rows when `match_fields` is
present. Skip null cells and missing trailing values. Fields include
`h` (handle), `n` (name), `k` (kind), `f` (file index), `l` (line), `m`
(`exact|prefix|substring|path|map`), `t` (term), `in` (trusted in-degree
bucket), `ep` (entrypoint or anchor), and optional `q` (qualified name
for same-file duplicates). Without `match_fields`, read the object keys.
Core callers can opt in with `OrientRequest(packed=True)`.

- `files` is a deduplicated path table. `file_matches` gives literal file
  hits as objects with `f`, `t`, and indexed declaration count `d`.
  A hit with `d: 0` is an indexed file with zero declarations.
- `unmatched_terms` lists terms without a match. `coverage.caps` lists the
  fixed names, paths, matches, weak, and files bounds. `name_omitted` counts
  excess names, and `files_omitted` counts distinct matching files omitted
  from the reply. `path_capped: true` marks path retrieval that hit its cap.
  Read `budget.dropped` for budget trimming.
- With empty terms, `map` gives bounded areas, entrypoints, and bridges as
  objects. `map.bridges` uses area indexes `a` and `b`, exact/scoped
  reference count `r`, import count `i`, and optional `path:line` example
  `x`. Budget trimming drops examples first, then bridges.

**Cold preview.** On POSIX, with nonempty terms and no index or metadata,
`preview: true` can return `coverage.scope="cold-preview"`, `partial: true`,
and `relations: "pending"`. It uses its own reply format and includes
parser-verified source windows of up to six lines and 600 characters.
The background build starts while preview considers up to 32,768 files,
scans up to 8,192 (64 MiB total, 256 KiB per file), and parses up to 24.
Check `coverage.stop`, skipped files, and unavailable grammars. Narrow
the scope when a name has multiple declarations.

```json
{"terms":["put"],"path_scope":"Lib/queue.py","preview":true}
```

Inspect the returned handle or omit `preview` on a new orientation to
wait for readiness and surface build errors. Repeat indexed orientation
if a declaration moved. Maps, existing indexes, and other platforms use
normal readiness.

### `synapse_inspect`

One batch inspection of the selected symbols under one read snapshot.

When `coverage.relations_index_only` is `"pending"`, treat all relation
groups, hypotheses and counts as historical. An empty group cannot rule
out a new caller. Verify the current source or retry after the watcher
finishes updating the index. An edit may still be undetected when the
marker is absent.

- Pass 1–8 compact handles or stable IDs in `symbols`. Start with 2–3 diverse
  anchors and reuse relation handles for follow-ups. The default `workspace_path`
  is `"."`. The optional `line` opens [a source window](#opening-a-known-line)
  within one symbol. The server caps responses at 2400 estimated tokens.
  Only core callers can override `InspectRequest.token_budget`.
- Use `mode="compact"` with one to three known handles or stable IDs to
  verify definitions, bounded source and one-hop relations. For example,
  after a path miss you can inspect both endpoints and an optional via
  symbol together. Compact mode skips parents, children, siblings and
  class peers. Omit `mode` when you need that structure.
  To prioritize source, add `focus="source"`. No other non-default focus is supported.
  Omit `line` and `column`, and send continuations separately.
  Check `coverage.scope` (`compact-one-hop`), omissions, stale source and
  missing selectors as in ordinary inspection.
- **Breaking:** In a batch, `siblings` can be a list or `{"from": i}`.
  The latter reuses the list at `symbols[i].siblings` in this response.
  The index is zero-based in the returned array, even when a requested
  symbol is missing. It always points directly to an earlier list in the
  same file. Read `siblings_omitted` on the current symbol. Only identical
  lists in the same order are shared, after budget trimming. Core callers
  keep inline lists unless they set `InspectRequest.share_siblings=True`.
- In ordinary inspection, each selected symbol includes the definition
  (`n` for name, `k` for kind, `f` for file index, `lines`, `sig` when
  available), a bounded source
  slice (`src`, normally 40 lines, up to 80, with `truncated` and `shortened` flags),
  `parent`, `children` (capped at 12 with `children_total`), `siblings`
  (up to 10 same-file peers as `{h, n, l}`, with
  `siblings_omitted` counting the rest), and four relation groups — `callers`, `callees`, `refs_in`,
  `refs_out` — at most 12 incoming and 12 outgoing groups (call and non-call
  groups share that bound), each group carrying its endpoint definition and up to
  3 sites (`more` counts the rest), every site preserving stored resolution
  (`exact|scoped|unique-name|ambiguous|unresolved`), confidence, usage kind, and
  location verbatim — plus unresolved incoming `hypotheses` by name with
  `hyp_total`. `in_total`, `out_total`, and omitted counts stay visible.
- When trimming incoming groups would leave two or more callers from only test paths
  or only non-test paths, inspection can replace the last retained caller with the first
  omitted caller from the other category at the same resolution and confidence. This
  path heuristic leaves the leading caller and neutral references in place.
- Unknown handles or IDs are listed in `missing`, never guessed. If a
  missing `s_` handle is malformed, `handle_hint` prompts you to copy the
  full handle from the earlier result. Retry only the missing symbol.
  A rejected line window can carry the same hint. Outgoing
  references whose target is unresolved keep their target name and stored
  resolution instead of a handle.

#### Following a call path

Pass two handles or stable IDs in caller-to-callee order. If you know the
specific helper the chain must pass through, include it between the endpoints
as `[start, via, end]`. Both legs may contain additional calls. Omit `line`,
`column` and continuation tokens. Leave out `focus` for the shortest response.

```json
{"symbols":["s_5yT8g5c5QpbdGgEr4q2J5w","s_4LY9cJcbF4dqlUAlrKDGdA"],"mode":"path"}
```

With `status="found"`, read the ordered `nodes` array for declarations
(handle, name, file, line). Each `hops[i]` connects `nodes[i]` to
`nodes[i+1]`. Its `file` and `line` locate the use. Structural hops include
usage kind (`use`), resolution (`res`) and confidence (`conf`). Backend hops
report `res="backend"` and a one-based UTF-8 byte `column` instead of `conf`.
When arguments or surrounding conditions matter, add `"focus":"source"`
to the same request. This is the only supported non-default path focus.
On POSIX, read `src[hops[i].src]` for the excerpt at hop `i`. Each excerpt
contains `text` and inclusive one-based `lines`. The hop carries a one-based
UTF-8 byte `column` and an `omitted` pair counting caller lines before and
after its requested window. Overlapping windows in a file share an excerpt.
Each window includes up to five lines on either side within the caller.

Check `coverage.source_omitted`, per-hop `source_rejected` and
`payload_complete`. Excerpts can be dropped to preserve the route under
budget pressure. A missing guard can lie outside the returned window.
For more context, inspect the **caller** handle with the use line.

The default search follows only references whose recorded usage proves a call in
the indexed language and whose resolution is `exact` or `scoped`. It
excludes neutral references, name-based guesses and unresolved targets.
The chain supplies structural evidence. It cannot prove runtime execution.

Bidirectional breadth-first search returns the first chain found within
one index snapshot. It expands the smaller frontier, preferring forward
on ties. Both directions and both legs share a limit of five hops and 64
symbol visits. With three selectors, the first leg reserves one hop and one
visit for the second leg. The search skips the destination on the first leg
and excludes earlier nodes on the chosen route from the second. It counts
the shared helper once and counts other off-route symbols again if revisited.
It never retries a different first leg if the second fails.
Each expansion samples up to 128 rows in SQLite rowid order before filtering
and ranking. An extra row detects truncation. Coverage reports `visited` and
`limits_hit` (`depth`, `nodes`, `fanout`, `fanin`). The search switches to
forward expansion if the incoming list is truncated or the new reverse layer
would consume more than half the remaining symbol slots. Both cases report
`fanin`. A missing intermediate declaration
can set `missing_endpoint`. Search coverage is always non-exhaustive.
`not-found` means no chain was established under these constraints.
For three selectors, `coverage.failed_leg` identifies `start-via` or `via-end`
on a miss. Neither leg is returned alone. A repeated symbol yields
`same-symbol`. `unknown-symbol` lists the missing roles in `missing`
(`start`, `via`, `end`). `over-budget` withholds the entire chain.

For [experimental verification in trusted projects](installation.md#verified-paths-in-trusted-projects),
require both `status="found"` and `coverage.scope="verified-backend-calls"`.
Check `coverage.provider` and the reported sites. A verified path uses one
generation throughout. A structural `found` has scope `indexed-exact-scoped-calls`.

`unavailable` can mean pending analysis, a failed provider or a request
spanning providers. `stale` means the evidence is no longer current.
Both leave reachability unknown. Inspect the caller alone for source and
[check the status and reason](provider-troubleshooting.md#verification-is-selected).

In trusted Go modules and in trusted C# or TypeScript projects
with the corresponding updated helper,
`outside-build` means the current build excludes at least one requested
file. `coverage.outside_build` lists the affected roles in request
order (`start`, `via`, `end`). For example, a caller in
a nested module can be indexed but outside the outer build. Stop polling
that generation. Inspect the source structurally or use a separately
trusted session for the owning module. A build change can bring the file
into scope. A selected file with no established route still yields
`not-found`. C# checks documents across the loaded project graph. An
inactive `#if` branch in an included document does not put that file
outside the build. TypeScript checks the full program. A TS, TSX or checked JS
file matched by `exclude` can still belong to the program through
an import.

In a trusted TypeScript project, verified paths can cross between
`.ts`, `.tsx` and [checked `.js`](installation.md#checked-javascript). For example, `<Card value={read()} onClick={save} />`
contains one explicit call to `read`. The tag and the callback value
alone establish no call to `Card` or `save`.

For Rust, `coverage.excluded_sites.declaration` counts calls where
the analyzer identifies a trait method, including one with a default
body. A possible implementation counts under `candidate`. Both counts
cover the analyzed batch. Neither proves which body runs.
Rust paths leave file membership unknown. For example, a file loaded
through `include!` can contribute executable code even when the analyzer
omits its document. A `not-found` result cannot rule out that call.

In a supported Python project, a verified path can follow `encode(data)`
inside `Codec.encode` to an imported function. Calls through a receiver
such as `self.encode(data)` remain outside this check.
For imported names, the [Python check](../research/navigation/NATIVE-0.9-49.md)
requires Pyright to connect the call to its implementation through
captured source modules. An external re-export or a module selected
through a stub can leave a gap even when both endpoints are local.
If Pyright confirms a possible write such as `bridge.forward = slower`
to the imported binding, Synapse withholds that hop even if the
assignment is conditional. It does not choose a fallback. Paths remain
static evidence. Dynamic changes such as `setattr` can escape this check.
A Python module that loses an import to another module of the same
name can still have verified internal calls. An error in any analyzed
file can make all verified Python paths unavailable until the error
is fixed. Structural inspection remains available.

For an explicit C# call such as `new Token(value)`, use the constructor
handle as the destination of a verified path. A matching hop reports
`use="object-creation"`. The enclosing type has a separate handle.

For two C# signatures sharing a block after `#endif`, a verified
path can name the active signature while the hop points to a line
outside that signature's indexed range. Use `focus="source"` on
the path to read the verified call site in the shared body.

#### Finding TypeScript service implementations

On POSIX, orient on a VS Code service such as `ICommandService`. Select the
top-level token constant or its matching same-name interface in the same file.
Pass one handle or stable ID, omitting `line`, `column`, `focus` and continuations.

```json
{"symbols":["<service handle>"],"mode":"di"}
```

With `status="found"`, each row in `candidates` gives the registration
`file` and `line`, the class name in `implementation`, its `declaration`
as `[file, line]` and its inspectable handle `h`. Multiple implementations
may coexist. A registration provides structural evidence only. Runtime
selection and execution depend on the application.

The probe recognizes platform `createDecorator` tokens with a string literal
or an earlier local `const` initialized with a string literal. It follows
up to two `refineServiceDecorator` calls through local declarations or direct
imports from the same platform API. Select the token used at the registration
site. The probe does not merge all refinements into their shared base token.
It accepts top-level `registerSingleton(token, Class)` calls with an optional
third argument.
It also follows `registerSingleton(token, new SyncDescriptor(Class, ...))`
when the wrapper resolves to the platform's exported class in the sibling
`descriptors.ts`. Such rows include `wrapper="SyncDescriptor"`. The handle
always opens the implementation. Descriptor arguments are never evaluated.
The probe checks unaliased relative `.js` imports and local or directly imported
classes. When no direct registration is found, the probe also checks one
forwarding module. It must import the token by name and explicitly export
the same binding under the same name. The row's optional `via` field gives
that module's path. The probe samples up to 1,024 import rows by basename.
It can miss additional registrations via other modules, aliases, longer
chains, type assertions, other wrappers and dynamic registrations.
`coverage.exhaustive` is always false, including when `payload_complete`
is true. Check `coverage.skipped` for stale, unavailable and limited reads.
The probe samples up to 1,024 invocation rows, parses at most 32 modules,
reads up to 8 MiB in total (256 KiB per module) and returns up to 12 rows.

`not-found` means the probe found no supported binding in scope.
`unsupported` and `unsupported-*` indicate platform, symbol or binding
restrictions. Other failures include `unknown-symbol`, `missing-grammar`
and `over-budget`. Use ordinary inspection to investigate gaps.

#### Reading a verified C# overload

Inspect one method with the default options. If its only visible invocation
is ambiguous and an approved Roslyn monitor already has a current result,
the response can include one entry in `published_calls`. Its `use` identifies
the call by one-based line and UTF-8 byte column. Read `provider`, `h`, `file`,
`line`, `source` and `truncated` for the verified destination. The original
`callees` row still describes the structural ambiguity.

For two or three visible invocations of the same ambiguous name, a ready
Roslyn monitor can provide `call_sites` in source order. For example, in
`Pick(amount) + Pick("a")`, use the second entry's `id` to follow the
string call. Copy it verbatim as the only item in `symbols`.

```json
{"symbols":["<second call_sites id>"]}
```

Check `definition` or `definition_rejected`. A site ID belongs to one workspace
and analysis generation. Inspect the caller again after edits or a restart.

Synapse keeps the source and relations first. If space is tight, the monitor
is busy or the evidence is unavailable, these fields are absent. Use the
position lookup below if you still need the destination.

#### Opening a verified call by position

Start `synapse serve --workspace DIR` with a trusted [project
backend](installation.md#optional-tool-directories) or use the
[Codex plugin](installation.md#codex-project-selection) with the same
grant and include the absolute `workspace_path` on every call. When the server
advertises `mode="definition"`, pass the containing symbol, the line and
the first UTF-8 byte column of the called name. Both numbers start at one.

If you only know the line, [open it](#opening-a-known-line) first.

```json
{"symbols":["<caller>"],"line":4}
```

For a line containing exactly `return leaf()`, an indexed call in
`window.calls` looks like `{"name":"leaf","column":8}`. Reuse that column
with the same caller and line. If you already know the position, go
straight to this request.

```json
{"symbols":["<caller>"],"mode":"definition","line":4,"column":8}
```

Check for `definition.h`, `file`, `line` and bounded `source`.
Check the returned role when present. A declaration can identify a
source location without proving a call edge.
The server uses the same [project and build](language-support.md#verified-paths)
as path lookup. When several projects are
[approved by manifest](installation.md#select-projects-by-manifest), the caller
selects the provider.

| Provider | `coverage.scope` | Limit |
| --- | --- | --- |
| `go/packages` | `saved-go-definition` | An interface declaration alone cannot identify the implementation. |
| `TypeScript` | `saved-typescript-definition` | TS, TSX and [checked JavaScript](installation.md#checked-javascript) share a project. Local JSX is unsupported. |
| `Pyright` | `saved-python-definition` | Direct calls to supported functions only. A method can be a caller without being a supported target. |
| `Roslyn` | `saved-csharp-definition` | A virtual method slot cannot establish the runtime target. |
| `rust-analyzer` | `saved-rust-definition` | Direct calls in the selected Cargo build. Calls inside closures are excluded. |

For a call such as `cart.total()` in a named top-level function, point at
`total`. The updated TypeScript helper can return `role="declaration"` for
a single method with a body on the receiver's own class. This identifies
the statically selected declaration. An override may execute at runtime,
so the declaration contributes no verified path edge. Union receivers,
interface signatures and inherited methods are outside this lookup.

For C# calls, a request by position can wait up to five seconds for an
existing Roslyn analysis. Ordinary inspection and lookups by call site ID
skip this wait. If the file changes, check the saved position again.

Retry briefly for `definition_rejected="pending"`. For `no-evidence`,
check the position in the saved file. If the correct position still has
no evidence, leave the destination unresolved.

If `definition` is absent from the advertised modes or lookup is
`unavailable` or `stale`, check the [trusted project setup](installation.md#verified-paths-in-trusted-projects)
and [provider status](provider-troubleshooting.md#verification-is-selected).

#### Opening a saved Kotlin definition

Start the [Kotlin source set](../backends/kotlin/README.md#kotlin-definitions)
with the approved compiler plugin. For `fun quote(s: String): Int = fee(s)`
on line 2, pass the caller handle and the first UTF-8 byte of `fee`.
Both coordinates start at one.

```json
{"symbols":["<quote>"],"mode":"definition","line":2,"column":29}
```

Check for `coverage.scope="saved-kotlin-definition"` and a `definition`
with provider `kotlinc`, handle `h`, file, line and bounded source.
Retry briefly for `definition_rejected="pending"`. A compiler failure,
including ambiguous overloads, can return `analysis-failed`. A rejection
leaves the target unresolved.

#### Opening a saved Java definition

Synapse advertises `mode="definition"` for a [trusted javac monitor](language-support.md#java-cli-setup).
Pass the containing method handle or stable ID and the first byte of the
invoked name as a one-based line and UTF-8 byte column. Omit focus.
For `Fees.pick(n)` in the [Java example](../backends/java/README.md#verify-a-java-call-from-the-cli),
use the handle for `quote`.

```json
{"symbols":["<quote>"],"mode":"definition","line":2,"column":35}
```

A fixed call returns `definition.h`, `file`, `line`, `source`, `truncated`,
`provider="javac"` and `role="call"` under `definition`. The coverage scope
is `saved-java-definition`. In this example, column 36 points inside
`pick` and returns `definition_rejected="no-evidence"`. Use column 35 for
the first byte of `pick`. Retry briefly for `pending`. Use ordinary
inspection for source if the mode is absent, or `mode="path"` to check a
proposed target.

#### Opening a clangd header definition

With [clangd enabled](language-support.md#clangd-header-definitions),
pass the handle of the function containing the direct call. For
`int total(int n) { return price(n); }` on line 2, the first UTF-8
byte of `price` is column 27.

```json
{"symbols":["<total>"],"mode":"definition","line":2,"column":27}
```

Check `coverage.scope="saved-clangd-definition"` and use `definition.h`
to inspect the header function. Missing approvals can yield
`definition_rejected="unavailable"`. A changed input yields `stale`.
This lookup adds no graph edges.

#### Opening a Dart definition

In the [Dart SDK example](language-support.md#dart-saved-file-definitions),
use the handle of `total` and point to the first UTF-8 byte of `price` in
`int total() => api.price();`. Both coordinates start at one.

```json
{"symbols":["<total>"],"mode":"definition","line":2,"column":20}
```

Check `coverage.scope="saved-dart-definition"` and
`definition.provider="Dart SDK"`. Pass `definition.h` to ordinary inspection
to read the top-level function. For `unavailable`, check that the imported
file is approved. For `stale`, restart the server with the saved files.
This lookup adds no call edges.

#### Opening a Lua definition

With [LuaLS enabled](language-support.md#lua-saved-file-definitions),
use the handle of the enclosing function. For a line containing exactly
`return rates.price(n)` on line 3, the first UTF-8 byte of `price` is
column 14. Both coordinates start at one.

```json
{"symbols":["<total>"],"mode":"definition","line":3,"column":14}
```

Check `coverage.scope="saved-lua-definition"` and `definition.provider="LuaLS"`.
Pass `definition.h` to ordinary inspection to read the method. If the
result is `unavailable`, check the approved module list. The lookup adds
no call edges.

If an approved file changes, restart the MCP server to capture the new
source. If the first lookup still returns `stale`, let the watcher finish
its next scan. Find the caller again and retry with its current handle
and coordinates. You can keep the restarted server running while the
index catches up.

#### Opening a saved PHP definition

Enable [PHPantom](language-support.md#php-saved-file-definitions) and
use the handle of the method containing the call. For a line containing
exactly `return Rates::price();` on line 6, the first UTF-8 byte of
`price` is column 15. Both coordinates start at one.

```json
{"symbols":["<quote>"],"mode":"definition","line":6,"column":15}
```

Check for `coverage.scope="saved-php-definition"` and a `definition`
with provider `phpantom`, handle `h`, file, line and bounded source.
A `definition_rejected` result leaves the destination unresolved. Use
ordinary inspection for source. This lookup adds no call graph edges.

#### Opening a saved Swift definition

Enable [Swift definitions](language-support.md#swift-saved-file-definitions)
with `--swift-sourcekit-lsp [PATH]` and an explicit workspace grant.
If the host advertises `mode="definition"`, pass one containing handle or
stable ID, the line and the first UTF-8 byte column of the identifier
(both one-based). Omit focus. Only a host with an explicitly trusted
isolated package and SourceKit-LSP can enable this
[Swift pilot](https://github.com/Locker-Room-Tools/synapse/blob/main/backends/swift/README.md).

```json
{"symbols":["s_5yT8g5c5QpbdGgEr4q2J5w"],"mode":"definition","line":1,"column":28}
```

Check `definition.h`, `file`, `line`, `source` and `truncated` inside
`definition`. The scope is `saved-swift-definition`. A rejection returns
`definition_rejected` instead. Retry ordinary inspection for structural
source. This lookup cannot see unsaved buffers and establishes no call.

#### Reading a Python call

On POSIX, use the containing symbol and the one-based file line where
the invoked identifier starts. This also applies to the final name of
a multiline attribute call.

```json
{"symbols":["s_5yT8g5c5QpbdGgEr4q2J5w"],"line":21,"mode":"snippet"}
```

`snippet.call` is the complete expression. An optional `snippet.header`
gives the nearest enclosing `if`, `elif` or `else` header for the branch
body. Each span has exact `text` and inclusive `lines`. The two spans can
be disjoint. `omitted_lines` counts whole symbol lines touched by neither
span. Other text on a returned line can be absent. A header can be dropped
for space (`coverage.header_omitted`). This mode shows syntax at a location
and makes no claim about the target or ownership of a nested call.

Synapse verifies a regular Python file of up to 128 KiB against the
current index hash before parsing with the installed grammar. Refresh
site coordinates after reindexing. Multiple calls on the requested line
can produce `snippet_rejected="ambiguous-call"`. The reply lists up to
eight supported positions in `columns` and counts additional positions in
`columns_omitted`. Select the first byte of the callee identifier using
one-based UTF-8 byte offsets from the start of the line, including indentation.
For `obj.run()` the selector points to `r`. In `    return int(str(0))`
the two positions are 12 and 16. To read just `str(0)`, send

```json
{"symbols":["s_5yT8g5c5QpbdGgEr4q2J5w"],"mode":"snippet","line":21,"column":16}
```

A successful selection echoes `snippet.column`. Ordinary relation rows
carry the line only. If the intended position is unclear, the file is
unsupported or the call does not fit, omit both `mode` and `column` for
the [ordinary line window](#opening-a-known-line). A stale source
requires a fresh index.

#### Choosing an inspection focus

Use `focus` when you know which evidence matters most. For example, to find
where a definition is called, pass a single handle.

```json
{"symbols":["s_5yT8g5c5QpbdGgEr4q2J5w"],"focus":"callers"}
```

| Focus | Priority | Single-symbol ceiling |
| --- | --- | --- |
| `default` or omitted | Balanced inspection | Ordinary limits above |
| `source` | Definition body | 80 head lines |
| `callers` | Incoming calls before other incoming references | 24 incoming groups |
| `callees` | Outgoing calls before other outgoing references | 24 outgoing groups |
| `impact` | Incoming calls and neutral references kept in separate fields | 24 incoming groups |
| `structure` | Children and same-file declarations, placing imports last | 24 children, 10 siblings |

Batches start with the ordinary section ceilings. Complete bodies of up to
80 lines can use spare space with default or source focus. The selected
priority applies to all anchors. Focus changes which evidence is kept under pressure and may
displace other sections. The overall limit remains 9,600 characters.
Check the returned counts, coverage and `src.next`. Impact covers one
hop only. It cannot establish runtime reachability or transitive effects.

Omit `focus` with `line`. A single `src.next` accepts `focus="source"` and
returns the same window as the token alone. Omit focus for mixed batches with tokens.

#### Reading site rows

Read each `callers`, `callees`, `refs_in` or `refs_out` row using `group_fields`.
Each group contains a list of use sites. Decode those rows and standalone
`hypotheses` using `site_fields`. A header appears once if its rows are present.

This excerpt shows `main` calling `run` at `app.py:21` and an unresolved
`lookup` call at `app.py:23`. The declaration of `run` is at `impl.py:10`.

```json
{
  "files": ["app.py", "impl.py"],
  "group_fields": ["h", "n", "f", "l", "sites", "more"],
  "site_fields": ["f", "l", "res", "conf", "use"],
  "symbols": [{
    "h": "s_5yT8g5c5QpbdGgEr4q2J5w", "n": "main",
    "callees": [
      ["s_4LY9cJcbF4dqlUAlrKDGdA", "run", 1, 10, [[0, 21, "scoped", "medium", "invocation"]]],
      [null, "lookup", null, null, [[0, 23, "unresolved", "low", "invocation"]]]
    ]
  }]
}
```

- A group gives the endpoint handle, name, file index, declaration line, sites
  and count of further sites in that group. Follow only non-null handles.
  A five-column row omits only the trailing `more` count, meaning zero.
  A sixth value of `2` means two additional sites **in this group**. Other groups can
  still be missing. Check `in_omitted`, `out_omitted` and coverage.
- Each site gives the file index and line of the use, resolution, confidence
  and usage kind. Both file indices refer to `files`. Lines are one-based.
  Missing values occupy a `null` slot. A row under `hypotheses` remains an
  unresolved name match even if the usage kind is `invocation`.

In ordinary and compact inspection, a selected file with `src_stale` has changed.
Its use lines are `null` throughout the response, including incoming copies and
hypotheses. If the source is unreadable (`src_unavailable`), indexed lines may
remain. In either case, `out_sites_index_only` marks any outgoing groups as
historical. Do not cite those names or positions as current. Refresh and
inspect again. A budget omission alone does not imply drift. Other files
may be unchecked, so verify their source before citing a line.

To recover named fields in Python, pair each row with its own header.

```python
for row in symbol.get("callees", []):
    group = dict(zip(payload["group_fields"], row))
    omitted = group.get("more", 0)
    for use in group["sites"]:
        site = dict(zip(payload["site_fields"], use, strict=True))
```

#### Class peers

When a selected class method has spare response capacity, its entry may also contain
`class_peers` with other direct methods as `{h, n, l}` and `class_peers_total`
with the count of all other direct methods. These handles expose class membership.
Inspection keeps the existing file and reference evidence and adds up to three new
handles per selected method and six per response. Absence of this optional field
does not establish that a class has no other methods.

#### Opening a known line

When a site gives you a use line, pass the handle of the symbol **containing**
that use. In the example above, the call to `run` is in `main` at `app.py:21`.
To read it, call `synapse_inspect` with these arguments.

```json
{"symbols":["s_5yT8g5c5QpbdGgEr4q2J5w"],"line":21}
```

Supply exactly one handle or stable ID and a positive integer `line`. Omit
`line` for ordinary inspection. MCP rejects an explicit `null`. Lines
are one-based absolute file coordinates in the current index snapshot. The
request rejects continuation tokens. After a reindex, the same coordinate
may refer to different code. Inspect the relation again if you need to verify
that the earlier use still exists.

The server checks the file bytes against the indexed hash before returning
`window`. It includes the handle `h`, file path `file`, full symbol span
`symbol_lines`, requested `line`, returned span `lines` and source `text`.
Both spans are inclusive. The window includes up to four lines on either
side, clipped to the symbol. It can shrink to the requested line under budget
pressure. `omitted_before` and `omitted_after` count the unreturned lines of
the symbol on each side. A complete payload may still omit symbol lines.
Request another line to see omitted context. Windows can overlap or split
a block.

When available, `window.calls` lists up to eight indexed calls owned by
the selected symbol on the requested line, in source order. Each entry gives
the written `name` and its one-based UTF-8 byte `column`. If the server offers
[`mode="definition"`](#opening-a-verified-call-by-position), reuse the same
symbol and line with the matching column. A position alone cannot identify
the destination of an overloaded call.

The source takes priority. `calls_truncated` flags a list that exceeded the cap
or did not fit alongside the source, when the flag itself fits. Missing hints
do not rule out calls. After an edit, reopen the line before reusing a column.

Coverage has scope `selected-symbol-source-window`. If `coverage.window_returned` is
false, check `window_rejected` for `unknown-symbol`, `out-of-range`, `stale`,
`source-unavailable` or `source-over-budget`. The last reason means that
even the target line and its metadata could not fit.

#### Source continuation

When `src.truncated` is true, use `src.next` to get the next non-overlapping
source window if you need more of the body. `remaining_lines` counts the
stored lines that have yet to be returned. It is present and positive
whenever `next` is present. The terminal window omits both.

```json
{"symbols":["<src.next token>"]}
```

Read `continuations` entries as `{h, f, lines, more, text, next?, remaining_lines?}`.
`more` indicates whether the stored body continues. Each window is clipped
to the stored span and capped at 256 lines. Budget pressure can halve the
window down to a 10-line floor. `next` always starts immediately after the
last returned line. A token sent alone uses the budget for source while
omitting relations and hierarchy. A mixed batch can shrink or omit the
window (`coverage.continuation_omitted`). Resend the same token alone for
the largest window.

The token has the form `c_<handle digest>@<start_line>:<16-hex fingerprint>`.
Its fingerprint binds the position, stored symbol span, and indexed file
hash. Copy it verbatim. The server verifies the saved file against the
index before returning a window. An edit can make the token `stale`; find
the symbol again and use a token from a current inspection.

Check `continuation_rejected` for `invalid`, `unknown-symbol`, `stale`,
`out-of-range`, or `source-unavailable`. These rejections have their own
field outside `missing`. `coverage.continuation_requested` counts requested
tokens. A continuation-only reply has no site rows.

#### Call semantics

`callers` and `callees` contain **call-proven sites only**. A call is never inferred
from either endpoint's declaration kind: a site counts as a call only when its stored
`usage_kind` is one the language advertises as proving that control transfers into the
target. Today that is `invocation` and `object-creation` for C#, TypeScript, TSX, and
JavaScript — `new Repo()` is a constructor invocation — and `invocation` for Python,
C, Go and Rust.

A C# creation site may identify the type without identifying a constructor
overload. A simple creation with a single matching explicit constructor
can return the constructor itself. A same-name property or field cannot
supply that endpoint.

Name resolution uses the source language by default. Four groups share
candidates across languages, covering JavaScript/TypeScript/TSX,
C/C++/Objective-C/CUDA, C#/F#, and Java/Kotlin/Scala/Groovy.
A shared name alone is a hint. Cross-group runtime bindings may be absent.
Orientation still searches the workspace across all languages.

Go and Rust can prove unshadowed direct calls to a unique same-file
function in the package or lexical module. Go also checks bare calls
between indexed files of one package directory. For a direct method call
`r.M()`, Go checks the named receiver, explicitly typed parameters and
block-local variables of type `T` or `*T` in a non-generic function or
method body. A single local declared with `var r = T{}` or `r := T{}`
also qualifies, including address forms such as `r := &T{}`. A single
local bound by a direct type assertion such as `r := value.(*T)` can
supply the same evidence. Inline assertions, comma-ok forms and
generic assertion targets remain outside this rule.
A package variable initialized by a direct call to a unique package
function can qualify when the function declares a single result of type
`T` or `*T`. A competing binding blocks its entire lexical scope. Function literals,
aliases, generic receivers and promoted methods stay unproven.

For `x.M().N()`, Go can follow the second method when the first is
proven and declares a single direct result of type `T` or `*T`.
In `for _, r := range x.M()`, a single direct result of type `[]T`
or `[]*T` can establish the type of `r` for calls in the loop body.
For `x.field.M()`, a direct named field of type `T` or `*T` on a
known package struct can identify the receiver. Longer chains, embedded
fields, promoted methods and interface results can leave gaps.

The Go package rules for cross-file functions and receiver calls exclude
test files, platform-specific filenames, build directives and cgo at either
endpoint. Receiver calls also require a unique unconditional owner type.
Conditional declarations can still block a name. Ignored or missing files
are outside the indexed package. Synapse does not load imported packages
or select a Go build configuration. Other selectors, conversions and
macros do not supply paths. Go methods include the package and receiver
in their qualified names. Rust members include their impl type
and trait where available. Rust can follow explicit paths to free
functions across file modules, including supported `use` aliases and
`crate`, `self` and `super` paths. This requires a unique conventional
crate root and a chain of file-backed module declarations. Competing
files, conditional declarations and unknown imports can leave gaps.
Explicit public re-exports of free functions can span up to eight
steps, including intermediate module aliases. Calls through `self`
and `Self` can cross inherent blocks in the same file when their type,
parameters and constraints match. A local non-generic struct can also
qualify a call by name, such as `Buffer::new()`. Trait dispatch, competing
methods and mismatched receiver forms remain outside this rule.
An explicit cross-file path such as `Buffer::new()` can identify
a public or crate-visible associated function on a struct without
generics or with one matching lifetime parameter. For `self.field.method()`, a concrete field path can
identify an inherent method in another file if both caller and
callee take `self` by value. Borrowed receivers can leave gaps.
Rust signatures skip outer docs and attributes
while source windows retain them. Plain inline hints alone do not prevent
a direct call match. Other function attributes can still prevent it.

For C, direct calls to a unique, earlier top-level function in the same
file and direct recursion can qualify as `scoped` with medium confidence.
A prototype alone is insufficient. Syntax errors block a call unless
every error is a single repeated modifier in a supported type position.
A conditional expression can hide later declarations from the parser.
Synapse can recover those declarations when two parses agree on the
name and range. Retry trees cannot establish calls.
Pointers, member calls, nested arguments and conditional compilation can
leave gaps. Local macros and intervening includes can block the proof.
Synapse does not preprocess headers or evaluate build flags. Check the
active build before relying on a path that depends on a macro.

C# checks method receivers, including generic and conditional calls. A
matching name on a different type cannot by itself prove a call. Simple
signature conflicts can rule out a target. Checks include local function
scope, generic interface arity and some local or imported extensions on
enums and structs. Explicit scalar receivers can also match parameterless
extensions when no built-in member or competing extension blocks them.
A partial class can provide evidence for `text[i].M()` when a local
variable reads a get-only string property through a private readonly
field and the index is a simple integer. The initializer must be the
first mention of that field within the first 1,024 bytes of the method.
For a direct static caller in a static class, two fixed-signature overloads can be distinguished
when exactly one accepts the positional argument count. Named arguments,
defaults, generic methods and qualified calls bypass this rule.
A nested class can call a unique static method in its immediate
enclosing static class when no closer binding competes. In a partial
class, an unshadowed property passed before a string and an optional
boolean can distinguish private overloads declared alongside it.
A constrained extension on an interface can match a known sequence
and a scalar argument when the element type and namespace are unambiguous.
A supported generic sequence can supply the element
type of a `foreach (var ...)` receiver in its loop body. Overloads, other extension methods
and dynamic receivers can still leave gaps or incorrect targets.

Everything else is returned as **neutral evidence** in `refs_in`/`refs_out` with its
usage kind verbatim. A C# `declared-type` reference (`void M(Repo repo)`) therefore never
makes `M` a caller of `Repo`, and a member read (`repo.Total`) is never a call even
though it shares the member-access syntax with one. Python base lists and bare decorator
names are likewise neutral.

For Python, `scoped` with medium confidence can follow a local function or class
through an explicit import, an alias or a simple re-export. For example, a call to
`run()` after `from pkg import start as run` keeps the spelling `run` and can point
to the definition of `start`. This assumes ordinary imports in regular packages at
the workspace root or under `src/`. A shadow, competing module, observed mutation,
unsupported syntax or import chain beyond 16 hops can prevent the match. The
ordinary structural and name-based rules still apply. Dynamic imports, custom
search paths and unindexed changes limit coverage.

If one endpoint carries both call and non-call sites, it is split into two groups; the
non-call sites are never upgraded to join the call group.

A language that advertises no call usage kinds produces **no callers or callees at all**,
and all of its evidence lands in `refs_in`/`refs_out`. Read
`coverage.extraction[].call_kinds`: an empty list means an empty `callers` proves
nothing about that language.

#### Coverage

Ordinary inspection reports `coverage.scope="selected-symbol-one-hop"`,
`resolution_model: "syntactic-structural"`, and `exhaustive: false`. Use
the counts for `selected` and `requested`, `relations_returned` and
`relations_omitted`, and `hypotheses_total` and `hypotheses_omitted`.

`extraction` describes the limits and `call_kinds` for the languages of
the selected symbols and returned sites. Its `completeness` is `partial`
by default, even with no listed limitations. If a selected symbol has
zero incoming references, this list also covers other indexed languages
with `evidence: false`. Check `extraction_omitted` for omitted languages.

| Source counter | Meaning |
| --- | --- |
| `source_truncated` | The definition exceeded the initial slice and remains incomplete. |
| `source_shortened` | The wire budget cut lines from the slice. |
| `source_omitted` | The wire budget removed the slice. |
| `source_stale` | The file changed since indexing. Its entry has `src_stale` instead of source. |
| `source_unavailable` | The indexed source could not be read. |

A slice can be both truncated and shortened. At the symbol level,
`src.truncated` means the displayed text is incomplete, and `src.shortened`
records budget trimming. See [Source continuation](#source-continuation).

Both MCP budgets use an estimate of four characters per token. The hard
limits are 3,200 characters for orientation and 9,600 for inspection.
Replies are valid JSON. Budget trimming drops weak evidence and hypotheses
early, reduces relation groups before dropping selected source, and gives
the first requested symbol priority. Under extreme pressure, check the
truncation envelope's `complete: false`. Narrow the request to recover
omitted evidence.

## Workspace readiness

Before returning indexed evidence, a navigation call checks that the index
is queryable and follows the current writer and extractor contracts.
These readiness failures trigger repair.

| reason | meaning |
|---|---|
| `no-index` | the SQLite index is absent, including on first use |
| `not-ready` | uninitialized, initializing, or a degraded/dead daemon |
| `stale-writer` | a live daemon whose index-writer contract this runtime cannot verify |
| `missing-grammars` | a parser required by the workspace is not installed locally |
| `stale-references` | stored relations were produced under older extraction semantics |
| `incomplete-handles` / `handles-unenforced` / `unreadable-index` | persisted rows lack a usable compact handle (or the uniqueness guarantee), so rendered handles could never resolve |

If a live daemon has a newer writer contract, automatic repair leaves it running.
Restart the MCP server with the updated Synapse installation or use the matching
CLI. Older daemons and those with unknown provenance can still be replaced.

The reference fingerprint covers the schema version, extractor version,
and packaged `.scm` queries. The readiness probe is read-only.
When repair is needed, `ensure_workspace` handles grammar installation,
daemon shutdown, locking, and the atomic rebuild. A call waits for any
concurrent repair and then verifies readiness again.

### `synapse_ensure_workspace` (full profile)

Explicit initialization/repair for setup, diagnostics, and recovery; the navigation tools
do this lazily on their own, so it is not part of the normal workflow.

- Parameters: `workspace_path="."`
- Returns: `workspace_path`, `action` (`initialized`, `reused`, or `repaired`),
  `initialized`, daemon health, and compact index counts
- Installs missing grammars, initializes or updates the index, and ensures a healthy daemon

Full-profile query tools reject uninitialized or degraded workspaces with an instruction
to initialize first. This prevents an empty SQLite database from appearing to be a valid
result.

## Canonical navigation (full profile)

Resolve a declaration first, then reuse its stable identifier:

```text
synapse_get_definition(name="synapse_find_references")
→ {symbol_id, handle, file_path, line_range, ...}

synapse_find_references(symbol_id="...")
→ {items: [...], files: [...], page: {...}}
```

Symbol summaries include both the internal `symbol_id` and the compact `handle`, so
full-profile results interoperate with `synapse_inspect`. Use `synapse_search_symbols`
only when the exact declaration name is unknown or multiple candidates need filtering.
Fall back to grep or file reads when a symbol is not indexed or exact source text is
required.

## Discovery and workspace overview

### `synapse_search_symbols`

Primary symbol lookup.

- Parameters: `query`, optional `kind`, optional `language`, `limit=20`, `offset=0`,
  `workspace_path="."`
- Returns: `items` containing compact symbol records and `page` metadata

### `synapse_project_map`

Compact workspace structure and high-value symbols.

- Parameters: `limit=50`, `offset=0`, `top_symbols_limit=20`, `workspace_path="."`
- Returns:
  - `tree` and `page` — one page of indexed files; `page.files` lists that page's
    paths. `limit`/`offset` page files only
  - `top_symbols` (+ `top_symbols_total`, `top_symbols_truncated`) — type and
    callable declarations only; namespaces and imports never fill slots. Ranked by
    kind relevance with a per-kind cap, so a class-heavy repository still surfaces
    records, enums, and methods rather than only classes
  - `namespaces` — `items` deduplicated and sorted, plus `total` (distinct names,
    independent of the item limit) and `truncated`
- `top_symbols` and `namespaces` are workspace-wide aggregates and repeat unchanged
  on every file page

### `synapse_workspace_stats`

Indexed file count, symbol count, and language mix.

- Parameters: `workspace_path="."`
- Returns: workspace statistics object

## Definitions and structure

### `synapse_get_definition`

Returns a declaration by `symbol_id` or exact `name`.

- Parameters: optional `symbol_id`, optional `name`, `limit=50`, `offset=0`,
  `workspace_path="."`
- Returns: one symbol, a paged `candidates` object for ambiguous names, or
  `{found: false, ...}` when nothing is indexed under that id or name
- At least one of `symbol_id` and `name` is required

### `synapse_get_file_outline`

Structural outline to call before opening a whole file.

- Parameters: `file_path`, `max_symbols=200`, `workspace_path="."`
- Returns: file metadata and nested symbols (each with kind, name, signature, and
  line range), or `{found: false, ...}` when the file is not indexed

### `synapse_get_symbol_context`

Structural context around one symbol.

- Parameters: `symbol_id`, `include_body=false`, `children_limit=50`,
  `children_offset=0`, `max_body_lines=200`, `workspace_path="."`
- Returns: the symbol, parent/children context, and optional body, or
  `{found: false, ...}` when the symbol is not indexed
- With `include_body=true` the body is the symbol's source, capped at
  `max_body_lines`; `body_truncated` reports when the cap cut the text

### `synapse_compact_context`

Minimum useful context for understanding one symbol.

- Parameters: `symbol_id`, `workspace_path="."`
- Returns: compact definition and relation context, or `{found: false, ...}` when
  the symbol is not indexed

## References and dependencies

### `synapse_find_references`

Finds usages across the workspace. Resolution is syntactic and name-based; results
distinguish confirmed matches from same-name possibilities instead of merging them.

- Parameters: optional `symbol_id`, optional `name`, `limit=50`, `offset=0`,
  `workspace_path="."`
- Returns:
  - `items` — relations bound to the target by a unique-name heuristic
    (`match: "heuristic"`), each with `line` and `byte_column`
  - `possible_items` (+ `possible_total`) — same-name relations whose target is
    ambiguous or unresolved; ambiguous entries carry `candidate_symbol_ids`
    (capped), `candidate_count`, and `candidates_truncated`, and must never be
    read as confirmed usages
  - `coverage` — `resolution_model`, `exhaustive: false`, per-language
    `extraction` (completeness, usage kinds, limitation ids), match-kind
    `counts`, and `zero_result: "no-indexed-matches"` on empty answers
  - `files` — every affected path across the whole result, not just this page
  - `page` (confirmed) and `possible_page` (ambiguous/unresolved) — both honour
    the same `limit`/`offset`, so ambiguous results past the first page are
    reachable; `page.files` is the page-scoped path list
- Both collections are ordered by `from_file_path`, then line, then byte column,
  then relation id, so paging is stable and duplicate-free
- `coverage.counts`, `possible_total`, and `candidate_count` always describe the
  full result; only serialized lists are capped
- Prefer `symbol_id`; use `name` only when a stable identifier is unavailable
- An empty result means no references are indexed under partial coverage — it is
  not proof the symbol is unused

### `synapse_get_dependencies`

Outgoing symbol relations.

- Parameters: `symbol_id`, `limit=50`, `offset=0`, `workspace_path="."`
- Returns: relation `items` and `page` metadata

### `synapse_get_file_dependencies`

File-level imports and dependencies.

- Parameters: `file_path`, `limit=50`, `offset=0`, `workspace_path="."`
- Returns: file dependency data, or `{found: false, ...}` when the file is not indexed

### `synapse_related_symbols`

Graph-like neighbors around a symbol.

- Parameters: `symbol_id`, `limit=20`, `offset=0`, `workspace_path="."`
- Returns: related symbols and paging data, or `{found: false, ...}` when the symbol
  is not indexed

## Index health and maintenance

### `synapse_watch_status`

Read-only daemon freshness and health.

- Parameters: `workspace_path="."`
- Returns: `running`, `backend`, `degraded`, `pending`, PID, timestamps, recent errors,
  `staleness_seconds`, `initialized`, and the resolved `workspace_path`

For a new workspace, MCP starts in bootstrap mode without a daemon. For an initialized
workspace, MCP startup and `synapse_ensure_workspace` enforce daemon health.

### `synapse_index_workspace`

Explicit incremental or forced indexing.

- Parameters: `workspace_path="."`, `force=false`
- Returns: compact indexing statistics

This is a recovery and administration tool, not the first step in normal navigation. A forced
rebuild is rejected while a live watcher owns the workspace.

## Configuration

Ignore rules resolve as three **ordered** layers — packaged defaults, the global layer
(`~/.config/synapse/ignore`), and the project layer (`<workspace>/.synapseignore`) — and the
**last matching rule wins**. A later layer can re-include what an earlier one ignored. The MCP
tools write the **project** layer only, so an ignore added for one repository never leaks into
another. `.synapseignore` is meant to be committed.

Patterns use gitignore syntax:

| Form | Example | Matches |
| --- | --- | --- |
| bare name | `node_modules` | that name at any depth, file or directory |
| directory only | `build/` | directories named `build` at any depth, never a file |
| root-anchored | `/dist` | only `<workspace>/dist` |
| workspace-relative path | `src/generated/` | only `<workspace>/src/generated/` |
| glob | `*.min.js`, `test_?.py`, `[Bb]uild/`, `docs/**` | matching names |
| negation | `!src/vendor/keep.js` | re-includes what an earlier rule ignored |

Absolute paths, `.`/`..` segments, and empty strings are rejected. Matching is case-sensitive
because patterns are compared against real path names. `.git` is always ignored and cannot be
re-included.

A path is decided component by component from the root down, as git does it: the first
component that resolves to ignored wins, so a negation beneath an ignored directory is inert
(`!build/keep.py` does nothing when `build/` is ignored).

Anchoring is relative to the resolved `workspace_path`. Passing a subdirectory as
`workspace_path` therefore selects a different, separately-anchored ignore file; every payload
echoes the resolved `workspace_path` so this stays visible.

If a layer still has a legacy `ignored_directories` list in its `config.json`, an ignore file
supersedes it; the superseded entries are reported in `shadowed_project_json`. The first write
adopts the ignore file and migrates those entries into it, reported as `migrated_from_json`.

### `synapse_get_config`

Ordered ignore rules with per-rule provenance and write targets. Safe before initialization.

- Parameters: `workspace_path="."`
- Returns: `workspace_path`, `project_config_path`, `project_config_exists`,
  `global_config_path`, `watch_poll_interval_s`, and an `options` map whose `ignore_rules`
  carries `type`, `semantics`, `project_source`, `project_ignore_file`, `global_ignore_file`,
  `accepted_forms`, `rejected`, `case_sensitive`, `always_ignored`, `add_with`,
  `remove_with`, `writes_to`, `layers`,
  `takes_effect`, `rules` (each `{pattern, scope, origin, line, negated, directory_only}` in
  evaluation order), `rules_total`, `rules_complete`, `skipped_lines`,
  `shadowed_project_json`, and `coverage`

`rules` is bounded at 200 entries; `rules_total` and `rules_complete` make that explicit. This
is the **rule list, not the set of ignored paths** — with negation, whether a path is ignored
depends on rule order, so no flat effective set exists.

### `synapse_add_ignored_directories`

Stop indexing paths by appending gitignore patterns to `.synapseignore`.

- Parameters: `directories` (list of patterns), `workspace_path="."`
- Returns: `workspace_path`, `scope`, `config_path`, `created`, `added`,
  `already_present`, `negated`, `not_present`, `removed`, `migrated_from_json`,
  `normalized`, `project_rules`, `takes_effect`, `coverage` (the add and remove tools
  share one payload shape; `removed` is populated only by the remove tool)

Patterns append to the end, so a newly added rule beats the rules already there. The file is
created (and any legacy entries migrated into it) when it does not exist. Any invalid entry
rejects the whole call and writes nothing.

### `synapse_remove_ignored_directories`

Resume indexing paths by editing `.synapseignore`.

- Parameters: `directories` (list of patterns), `workspace_path="."`
- Returns: the same fields as `synapse_add_ignored_directories`

A pattern the project file owns is deleted and reported in `removed`. A pattern inherited from
a built-in or the global layer cannot be deleted there, so a negation is appended instead and
reported in `negated` — that is how a built-in gets turned off. `.git` is the exception and
stays ignored. A pattern that is not ignored anywhere is reported in `not_present` and is not
an error.

### Applying a change

No reindex is required. Ignored files leave the index and restored files re-enter it on the
next watch sweep. `watch_poll_interval_s` is the base interval. Quiet automatic watchers
using native events can extend safety sweeps to 30 seconds. Call
`synapse_index_workspace` to apply the change immediately.

## Pagination

Paged tools accept `limit` and `offset` and return a `page` object containing the total and
continuation metadata. Preserve the same filters and workspace path while advancing `offset`.
Prefer focused queries and small pages to keep agent context compact.

## Workspace paths

The global MCP integration resolves the nearest Git root from the agent process directory.
Most calls should leave `workspace_path="."`. Project-scoped configs continue to pin one
absolute workspace, and explicit absolute paths remain available for advanced multi-workspace
use.
