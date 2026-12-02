# Pinned public repositories for navigation and scale tests

The three GitHub recursive trees were complete. Counts cover blobs in the recorded trees, including documentation, tests, and generated sources. The recognized count uses Synapse path-extension detection before workspace ignore rules. It is an upper bound on the number of files the crawler will index. Git history is excluded.

| Snapshot | Blobs | Bytes of blobs (decimal MB) | Recognized by extension | Examples |
| --- | ---: | ---: | ---: | --- |
| [CPython](https://github.com/python/cpython/tree/203e49aa3fbde9afa8521208552a27b971873621) | 5,784 | 129.6 | 3,618 | 2,387 Python, 1,159 C |
| [VS Code](https://github.com/microsoft/vscode/tree/3677fc95d0132b38fd8e8b64b8946d4709499eca) | 22,219 | 372.1 | 17,144 | 16,455 TypeScript, 255 TSX |
| [Roslyn](https://github.com/dotnet/roslyn/tree/3b97f1916f6b909b5534224aea0659ee52e9672b) | 35,505 | 459.7 | 18,432 | 18,313 C# |

1. CPython. Discover class assignments in nested class-level control flow with the Python AST, then join them to indexed fields by path, owning class, name and line. Separately test navigation between two conditional implementations of the same symbol. Compare cold indexing, a second unchanged scan and a one-file addition on an expendable workspace.
2. VS Code. Follow an extension-provided command from extension host through main-thread dispatch to the workbench command service. Relevant anchors are in src/vs/workbench/api/common/extHostCommands.ts, src/vs/workbench/api/browser/mainThreadCommands.ts and src/vs/workbench/services/commands/common/commandService.ts. Freeze behavioral questions and target declarations before inspecting new sessions.
3. Roslyn. Compare indexed C# declarations with the compiler syntax tree and sample generic, overloaded and partially declared types. Use the full snapshot to measure indexing/RSS, then compare default orientation with a previously frozen file-scoped query. The compiler source includes Visual Basic, which this Synapse run does not support. Source retrieval and correctness are scoped to supported languages.

## First CPython baseline

Synapse candidate bf21f01, writer 8, CPython 3.14.4 runtime on macOS arm64, offline grammar loading with separate SYNAPSE_DATA_DIR. The archive identifies itself as CPython 3.16.0a2+dev. Measurements are single sequential samples per phase. The no-change scan ran concurrently with an AST cross-check and a navigation smoke.

| Phase | Result |
| --- | --- |
| New database | 269.578 s, 3,590 indexed files, zero failed files, 172,084 symbols, peak RSS 952,008,704 B, SQLite 720,453,632 B |
| Repeat unchanged | 1.918 s, 3,590 skipped, zero reindexed |
| New isolated-symbol file and manual scan through inspect | 3.137 s, one indexed, 3,590 skipped. Probe file removed and its removal indexed after measurement. This excludes watch-poll delay. |
| Conditional function lookup | Both implementations of inspect.ismemberdescriptor appeared at Lib/inspect.py lines 241 and 249 with the expected source |
| Conditional class assignment AST join | 120/120 assignments matched file, line, field or constant kind, name and owning class name in the 2,266 indexed Python files parseable by the 3.14.4 AST. Another 97 indexed Python files failed that independent AST parser and are excluded. The oracle covers single bare-name assignment targets in class suites under control flow. |

## Next measurement

Use Roslyn in three stages. The compiler syntax directory (`src/Compilers/CSharp/Portable/Syntax`) contains 139 C# files, its enclosing Portable directory contains 1,167, and the complete tracked tree contains 18,313. The archived paths and contents were verified against all 35,505 Git blobs at the listed commit.

For the watcher experiment, edit a leaf declaration and then a widely referenced declaration on the same revision. Measure from save to the first inspection showing the new source and expected relations. Compare each settled index with a fresh rebuild. Record repeated timings, polling interval, resource use and the number of dependent files updated.
