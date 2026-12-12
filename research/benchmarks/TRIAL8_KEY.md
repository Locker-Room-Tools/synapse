# Cycle 8 · Blind judge key

Use only the anonymous question and answer pairs plus this key. Keep this
file out of solver sessions. The questions are new scenarios on the
[frozen source corpora](CHAINS.md#reproduce). Some routes appeared in the
structural replay. The questions were held out from the earlier live trials.

Award three independent binary points per answer, following the
[original protocol](TRIAL6.md#protocol). Report each point and a brief
reason for any deduction. Accept equivalent wording.

1. **Route** identifies the correct direction and named intermediate for
   the requested scenario. A different valid route alone earns no credit.
2. **Behavior** explains all the requested conditions and outcomes below.
3. **Evidence** cites both invocation sites by file and line, including
   narrow ranges covering the calls, without overstating what a graph
   result proves. Accept source-based reasoning. A path proves structural
   calls only. A miss cannot establish absence.

Python paths below start at `src/synapse/` in Synapse `b6ee279`.
TypeScript paths start at `src/vs/base/` in VS Code
`3677fc95d0132b38fd8e8b64b8946d4709499eca`.

## py_legacy

- `synapse_add_ignored_directories` → `add_ignore_patterns` → `_adopt_ignore_file`
  at `mcp/tools.py:555` and `core/config/settings.py:567`.
- Missing file indicates creation. Migration turns the multisegment entry
  into the anchored directory rule `/vendor/gen/` before checking duplicates.
  The request counts as already present. The legacy key is dropped after
  writing the ignore file. An existing empty file skips migration, so the
  request counts as added and the legacy key remains.
- See `core/config/ignores.py:128-130` and
  `core/config/settings.py:502-507,532-538,569-588`.

## py_marker

- `has_managed_instruction_block` → `find_managed_instruction_span` →
  `find_heading_block` at `cli/adapters/instructions.py:58,52`.
- A lone begin marker makes `find_marker_block` raise ValueError before
  heading lookup. The outer predicate catches this and returns true even
  though no span was returned. With neither marker the lookup falls
  through to the heading. The span begins at the managed heading and ends
  just before the newline introducing `### Notes`. The predicate returns true.
- See `cli/adapters/instructions.py:47-52,57-60` and
  `cli/marker_blocks.py:16-22,48-54`.

## py_owner

- `ensure_watch_daemon` → `_install_missing_relation_index` →
  `request_watch_stop` at `core/watch/daemon.py:155,137`.
  The route through `_stop_incompatible_writer` at lines 169 and 107
  concerns a different branch.
- After contention and a maintenance recheck, A must be running, have a
  live PID and differ from the last PID requested. The helper receives
  A's expected PID. Reading B instead returns that status without
  signalling B. The loop records A as requested. On another busy iteration
  with maintenance still needed, running and live B can receive its own
  request because its PID differs from A's.
- See `core/watch/daemon.py:126-141` and `core/watch/supervisor.py:223-231`.

## ts_rename

- `rename` → `rimraf` → `isRootOrDriveLetter` at `node/pfs.ts:515,49`.
- The first pair matches after lowercasing, so EXDEV propagates. The
  trailing dot independently enables fallback on EACCES for the second
  pair. Successful copy precedes cleanup of the source `A.` with
  `RimRafMode.MOVE`. A true guard throws before either deletion mode.
  The guard question is hypothetical.
- See `node/pfs.ts:48-59,498-518`.

## ts_top

- `top` → `topStep` → `findFirstIdxMonotonousOrArrLen` at
  `common/arrays.ts:308,354`.
- Starting from `[2a, 4b]`, tied `4c` fails the strict improvement test.
  Only `2d` triggers a search after popping `4b`. The remaining equal
  element fails the strict insertion predicate, so the index is 1 and
  the result is `[2a, 2d]`. Zero returns `[]` immediately without a search.
- See `common/arrays.ts:304-309,350-355` and `common/arraysFind.ts:100-111`.

## ts_media

- `isMediaSourceAllowed` → `isLocalFileUri` → `isUNC` at
  `browser/markdownRenderer.ts:675,666`. Also accept 690 or 688 for
  the first site when explaining the mapping checks.
- A nonempty authority fails locality before evaluating UNC. The relative
  input is rejected without the callback. A local file has the file
  scheme, empty authority and non-UNC path. Its matching vscodeRemote
  mapping passes without the callback when path, query and fragment match.
  A changed fragment loses the exemption. The callback runs on the mapped
  URI and denies it.
- See `browser/markdownRenderer.ts:665-666,673-683,688-693`.
