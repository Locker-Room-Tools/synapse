# Reproducing a duplicate symbol handle across an in-place upgrade

A new SQLite index reproduced the error with a two-line Python file named `sample.py`.

```python
class Example:
    FIELD = 1
```

| Parser from release | Packaged Python symbol query | Extracted rows | Fresh index result |
| --- | --- | ---: | --- |
| 0.6.1 | 0.6.1 | 2 | Success |
| 0.6.1 | 0.6.3 | 3 | UNIQUE constraint failed: symbols.handle |
| 0.6.2 | 0.6.2 | 2 | Success |
| 0.6.2 | 0.6.3 | 3 | UNIQUE constraint failed: symbols.handle |
| 0.6.3 | 0.6.3 | 2 | Success |

The fixture used isolated copies of the release sources. In a separate live-process check, we parsed the file with 0.6.2, replaced only its on-disk `queries/python/symbols.scm` with the 0.6.3 file, parsed again in the same interpreter, and ran the ordinary indexer with an empty database. The replacement changed the extracted row count from two to three and reproduced the same error.

The new query uses `#not-has-ancestor?` to exclude class and function bodies from a module-binding capture. Older parsers execute the query without the callback implementing this predicate. Two captures of the same uppercase class assignment then normalize to `constant`. Both have the same source byte range [19, 28), stable ID `python:sample.py:constant:Example.FIELD:2` and handle `s_EC21dBBgZR7kRWjOQgdjPQ`. The unique constraint detects the repeated declaration. A fresh 0.6.2 parser with the 0.6.3 query also emitted repeated IDs in ten Python files in a Synapse development checkout, including the uppercase enum members in `src/synapse/cli/adapters/model.py`. [0.6.3 parser and query change](https://github.com/Locker-Room-Tools/synapse/commit/0c63e19)

As a separate current-release control we indexed `if state: VALUE = 1; VALUE = 2` with the published 0.6.5 wheel. Orientation returned two exact hits for `VALUE`. Inspection distinguished the declarations through signatures `VALUE = 1` and `VALUE = 2`, with stable ID suffixes `:1` and `:1@2`. Both source windows contain the same line, as expected. The process-local query snapshot shipped in 0.6.4 preserves the installed query bytes paired with a running extractor. Restarting a server launched before that change picks up the new behavior. [Query snapshot and upgrade regression test](https://github.com/Locker-Room-Tools/synapse/commit/08a2164)

## Workspace controls and recovery

The published 0.6.5 wheel indexed a disposable copy of all 173 Python paths from the affected workspace and produced 3,686 distinct symbol IDs and handles. The repeat scan and forced rebuild passed. A real stdio MCP session and polling watcher handled adding, editing and removing a function. After the edit, inspection of the original handle returned the updated body. A separate test upgraded a copy of the existing workspace database with 0.6.5 and rebuilt the same inventory successfully.

The installed CLI and the recorded writer were 0.6.3. The connected MCP process started before the release of 0.6.2. These observations support the mixed-version explanation, although the exact parser loaded in the original process was not measured. The recovery for a pre-snapshot server is to run the upgraded installation in a fresh MCP process. The backup controls support retaining the existing index during this upgrade.
