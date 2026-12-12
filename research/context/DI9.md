# Cycle 9 · Service inspection on the VS Code archive

The pinned VS Code archive at `3677fc95d0132b38fd8e8b64b8946d4709499eca`
has 22,219 tracked entries. Indexing the archive yielded 16,734 files,
508,244 symbols and 187,644 imports. We kept the normal language and
ignore filters. The [cycle 8 test](DI8.md) used 1,125 selected files.

## Compiler comparison

The expanded [TypeScript checker](di_checker.cts) found **884 confirmed
sites** across 614 token declarations. All 883 existing labels survived.
The extra registration at `build/vite/setup-dev.ts:17` uses explicit
`.ts` imports, which the runtime probe does not follow.

| Stage | Matches on the expanded inventory |
| --- | ---: |
| Cycle 8 runtime on the archive | 833/884 |
| Cycle 9 runtime on the archive | 856/884 |

Every returned registration matched the token declaration, registration
call and implementation declaration by file and line, including multiplicity.
All 833 original bindings survived. Coverage rose from 94.2% to 96.8%.
The old 883-site denominator gives 856/883 on both the archive and subset.

- All ten platform `SyncDescriptor` registrations gained inspectable targets.
  A fabricated wrapper, type-only import, conflicting binding or stale module
  cannot establish a descriptor target.
- Thirteen more bindings (nine imported classes and four local) had been
  blocked by property writes such as a counter increment. The DI query now
  distinguishes these from rebinding the constructor, including assignments
  inside computed keys.
- A real stdio client followed `IMeteredConnectionService` through the wrapper
  at `src/vs/platform/meteredConnection/electron-browser/meteredConnectionService.ts:48`
  to the `NativeMeteredConnectionService` class on the selected subset.

| Missing cases | Count |
| --- | ---: |
| Refined service tokens | 9 |
| Nonliteral factory keys | 6 |
| Indirect or unsupported token imports, including the build script | 7 |
| Inline classes | 3 |
| Type assertion | 1 |
| Oversized token module | 1 |
| Unsupported implementation module | 1 |

598 requests returned candidates, seven returned `not-found` and nine
returned `unsupported-token`. Of 614 payloads, 31 reported omissions,
including 30 with a read limit. These counts describe the filtered inventory.
The checker starts with TypeScript files selected by spelling and verifies
top-level calls. It cannot certify arbitrary DI frameworks, dynamic
registrations or runtime selection. The compiler stays outside Synapse.

## Isolating import lookup cost

For the quoted path query SQLite chose `idx_symbols_kind`, scanning imports
for every batch of names. Wrapping the kind equality in `likely(...)` let
the planner select `idx_symbols_name` with no new index. We ran each of the
614 requests twice on the same already-built archive database, alternating
which query ran first for successive sorted token declarations. All other
code and inputs were identical. All 614 output strings matched byte for byte.

| Median core inspect cost | Prior query | Name lookup |
| --- | ---: | ---: |
| Elapsed | 75.87 ms | 20.30 ms |
| Process CPU | 74.41 ms | 19.82 ms |

These times exclude workspace initialization, transport and compiler work.
The archive database was built with the cycle 9 imported-base resolver
before the final watch qualifier and mutation guard changes. DI uses indexed
invocation sites and import spellings and verifies current source on demand.

## Reproduce

Use the [compiler setup](DI.md) and its candidate manifest. Extract the
entire pinned Git archive into a fresh `ROOT`, keeping all paths intact.
Run the current checker with TypeScript 6.0.3.

```sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
node "$DI_CHECKER" "$ROOT" .ai/di/sites.json --workspace-targets > .ai/di/workspace.json
python -m synapse index "$ROOT" --force
python -m research.context.registrations8 "$ROOT" .ai/di/workspace.json
```

For the isolated timing comparison use the audit loop with the same
`InspectRequest` twice per token. In the control replace only
`likely(kind = ?)` with `kind = ?` in `ReadProjections.files_importing`.
Compare the strings before JSON decoding and time only `inspect_symbols`.
