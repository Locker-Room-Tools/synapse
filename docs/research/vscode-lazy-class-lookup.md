# Opening a VS Code class before global reference resolution

A research probe recovered the verified source of `MainThreadCommands` in 0.51 s median, including file discovery. It used the existing Synapse 0.6.7 handle and read the decorator on line 16. The median elapsed time for a fresh Python process to finish and write the answer was 0.61 s. The input was the exact class name, without a path or handle. [Pinned class](https://github.com/microsoft/vscode/blob/3677fc95d0132b38fd8e8b64b8946d4709499eca/src/vs/workbench/api/browser/mainThreadCommands.ts#L16-L21)

## First response

| Fresh process | Discovery (ms) | Parse and open (ms) | First response including discovery (ms) | Python process through exit (ms) | Reopen by handle (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 609.726 | 15.287 | 625.013 | 779.374 | 0.046 |
| 2 | 472.249 | 15.117 | 487.367 | 588.067 | 0.071 |
| 3 | 499.171 | 13.571 | 512.743 | 608.698 | 0.045 |

Each process ran the release crawler on the full pinned checkout, grouped the 16,366 eligible TypeScript and TSX paths by case-folded filename stem, and parsed only the single candidate for this name. It selected a class declaration by its exact, case-sensitive AST name. The release parser extracted that file's symbols and raw references. The probe performed no global resolution. It kept the selected symbol and digest in memory by handle and verified the current file bytes before returning up to six source lines. On a changed file the same read returned `stale` in a synthetic drift check.

The probe returned `s_Uq7Ku7w-cVSRZE2LDA-O2w`, the class span 16–98, and the verified source window 16–21. It marked both `incoming_relations` and `outgoing_relations` as `pending`. Multiple matches have separate paths and handles. The only negative result is an empty list within the probed filename set. A repeat handle lookup rechecks the digest without reparsing. Concurrent edits elsewhere can change the candidate set after discovery; these measurements used a fixed checkout.

## Scope controls

The completed 0.6.7 eager index contained the same number of eligible TypeScript and TSX files. We compared the handle, stable ID, file path, entire class span and indexed file hash for every returned declaration. All five returned declarations matched. The comparison also checked that the probe found every indexed class with the expected name and filename stem for these four queries.

| Exact name | Candidate files parsed | Classes returned early | Classes in the eager index |
| --- | ---: | ---: | ---: |
| MainThreadCommands | 1 | 1 | 1 |
| Range | 6 | 4 | 8 |
| DisposableStore | 0 | 0 | 5 |
| SynapseMissingFixture | 0 | 0 | 0 |

Across the eager index, 3,819 of 17,159 TypeScript and TSX class declarations (22.3%) had a case-folded basename stem matching the class name. Of 14,922 distinct class names, 3,663 (24.5%) had at least one such declaration, and 3,516 (23.6%) had all their declarations in matching files. These counts describe the filename rule's reach on this revision; agent query frequencies may differ substantially.

The `Range` result shows why returning several candidates still requires a partial-coverage marker. The probe gave identical empty results for a real class and a made-up name. An empty filename search needs a route to a wider search. A scoped content search is a candidate for another experiment.

## Reproduction and limits

Use the VS Code commit `3677fc95d0132b38fd8e8b64b8946d4709499eca`, the corpus ignore rules from the baseline, and Synapse 0.6.7 with its release dependencies and installed TypeScript and TSX grammars. Run each first-response repetition in a fresh Python process. The script's `first_response_ms` starts immediately before crawling. The process column includes launching the interpreter, imports, JSON output and exit, measured by an outer `perf_counter` around `subprocess.run` with captured stdout. The independent eager oracle opens its SQLite database read-only after the probe has finished. [Script](vscode-lazy-class-lookup.py) · [Corpus description](vscode-command-navigation.md)

```sh
python docs/research/vscode-lazy-class-lookup.py probe "$VSCODE" MainThreadCommands
python docs/research/vscode-lazy-class-lookup.py probe "$VSCODE" \
    MainThreadCommands Range DisposableStore SynapseMissingFixture > trial.jsonl
python docs/research/vscode-lazy-class-lookup.py compare "$FULL_INDEX" trial.jsonl
```

This prototype operates on a copy already present on disk, with OS caches left intact, on shared macOS arm64 hardware. It runs outside the MCP server and uses a process-local candidate list. Each new process pays discovery again. We tested the first class source and handle reopens. Serving this through MCP would require a public partial-coverage contract, invalidation of the candidate list on edits, and a way to continue name searches beyond filename matches. The full command task still needs global relation evidence.
