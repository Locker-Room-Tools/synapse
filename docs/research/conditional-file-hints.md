# File hints after an empty first orientation

Keep the default orientation unchanged. Neither candidate session received file hints. The two questions therefore measured activation of the proposed condition and supplied no observations of its effect on navigation once active.

## What the agents searched for

Both HTTPX sessions included `_redirect_stream`, `IteratorByteStream` and `encode_content` in their first query. Both Click sessions included `LazyFile`, `open_stream` and `_AtomicFile`. None of these identifiers appeared in the questions. Each first orientation supplied paths to relevant implementation files. All four agents could proceed from structural evidence already present. The traces show the terms the agents chose; their prior familiarity with either package is unknown.

## Fresh session measurements

| Task and arm | Paths in first orientation | First accepted source (tool call) | Tool calls | Model requests | CLI input + output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| HTTPX, baseline | 6 | 2 | 4 | 6 | 160,211 |
| HTTPX, candidate | 7 | 2 | 5 | 6 | 159,461 |
| Click, baseline | 5 | 2 | 9 | 8 | 227,103 |
| Click, candidate | 7 | 2 | 5 | 7 | 188,866 |

All four second calls used `inspect` and returned source within the frozen definition bounds. All 23 tool calls succeeded. All 16 MCP responses matched the server log. Replaying all five orientation requests from fresh indexes produced byte-identical baseline and candidate payloads for each request. The differences in calls and tokens reflect variation across independent sessions; neither candidate exposed a hint. CLI totals include cached input and exclude the grading pass.

An independent grader received only the anonymous answers, questions and rubric. Each of the four answers earned 4/4 (8/8 per arm).

## Study design

The candidate could suggest up to four paths when the first successful orientation of a fresh session returned an empty `files` table. Both arms used Synapse 0.6.3. The candidate searched text from indexed Python files in scope, ranked files by the number of distinct query terms with literal matches (including case-sensitive word components), broke ties by the number of distinct matching strings and then by path, and kept the longest prefix that fit the existing 800-estimated-token wire budget. The original matches and file table remained available. Later orientations in the candidate arm used the ordinary response.

Two public Python distributions supplied complete production Python source trees. The trial checked each file against the installed distribution manifest. The questions, accepted definitions and four binary grading criteria per question were frozen before retrieval. Each question ran once in each arm with independent sessions, free choice of search terms, and a read-only shell. The arm order was reversed on the second task. The requested model was `gpt-6.2-sol` at low reasoning effort in Codex CLI 0.172.0.

| Source distribution | Python files | Question | Accepted source |
| --- | ---: | --- | --- |
| HTTPX 0.28.1 | 23 | Why can a fully sent generator POST fail after a 307 redirect but work after a 303? | Content encoding and stream iteration in `_content.py`, redirect construction, method and stream selection in `_client.py` |
| Click 8.4.1 | 17 | When does a lazy atomic output become visible, and what happens to stdout on cleanup? | File conversion in `types.py`, lazy open and close in `utils.py`, temporary-file replacement and stream selection in `_compat.py` |

A path counted as useful when it appeared as a new hint and the agent followed it to source covering an accepted definition. A filename by itself did not count as a read. The decision rule required attributable benefit on two distinct tasks with preserved accuracy before expanding the trial. Source distributions omit the tests and documentation present in upstream Git checkouts.

## Historical controls

The archived Gallery query previously led two agents to follow file hints on a synthetic fixture. Replaying its first query on 0.6.3 produced the same four paths. The response grew from 417 to 480 characters, within its 3,200-character cap. This checks that the implementation can emit the intended evidence.

As a separate retrospective check, every first symptom query in the eight-case Synapse vocabulary-gap panel had a nonempty file table (2 to 13 paths). Five missed the accepted declaration. Four of those five still included a target file. This illustrates how missing a declaration and receiving an empty file table select different cases. The counts come from archived queries on an earlier engine and do not estimate current usage frequency.

In the earlier native compound-orientation and additive-compound trials, all 12 first responses delivered paths (2–11 each). Those sessions cover five distinct questions on public Synapse checkouts, with one question reused across trials. Six sessions used the respective baseline and six used the earlier experiments. This is a separate historical denominator; it is not pooled with the eight vocabulary-gap queries or the new matched pairs.

## Follow-up on EFCore.BulkExtensions

Four multi-file questions from documented user scenarios were frozen with twelve accepted C# declarations at commit `725715ba8e6fddff964643a35e80a719e1928c11`. Each fresh session received the project name and one question, with the 0.6.3 MCP schema and no repository evidence. The first call was recorded, then replayed on the archived source with 89 indexed files, 2,112 symbols and zero reported file failures. This measured retrieval without running the remainder of an answer session.

| Scenario | Files in first response | Accepted files present | Accepted primary handles |
| --- | ---: | ---: | ---: |
| SQL Server inserts returning generated IDs | 8 | 3 | 1 |
| Synchronization with an empty list and a deletion filter | 8 | 3 | 2 |
| Saving tracked parents and children with generated keys | 5 | 1 | 0 |
| PostgreSQL upserts with custom match columns | 3 | 1 | 2 |

First-call terms in table order, with agent spelling preserved.

- `BulkInsert`, `SetOutputIdentity`, `DbContextBulkTransaction`, `SqlServerAdapter`, `SqlBulkCopy`, `LoadOutputData`, `UpdateEntitiesIdentity`, `MergeTable`
- `BulkInsertOrUpdateOrDelete`, `InsertOrUpdateOrDelete`, `DbContextBulkTransaction`, `SetSynchronizeFilter`, `SqlQueryBuilder`, `SqlServerAdapter`, `MergeTable`
- `BulkSaveChanges`, `DbContextBulkTransactionSaveChanges`, `OnSaveChangesSetFK`, `SetOutputIdentity`, `TopologicalSort`, `SetForeignKeys`
- `PostgreSqlAdapter`, `PostgreSqlQueryBuilder`, `UpdateByProperties`, `CreateUniqueIndex`, `DropUniqueIndex`, `HasUniqueIndex`, `ON CONFLICT`, `CheckHasUniqueConstraint`

The four queries all returned an accepted path. None activated file hints. For the tracked-entity question, the first response lacked an accepted handle in primary and weak matches. A post-hoc batch inspection of the first three primary handles exposed one accepted handle. The experiment did not observe a subsequent agent choice.

Ten of the twelve frozen target declarations had a corresponding indexed symbol at the source location. In the indexed PostgreSQL query-builder file, two methods at lines 357 and 395 had no corresponding symbol despite appearing in the archived source. The indexing summary alone would not reveal this gap. It merits separate C# parser investigation.

## Follow-up criterion

Collect naturally occurring first requests with empty file tables on unfamiliar public projects. Freeze their original terms and accepted definitions before evaluating any hints. First check whether the budgeted hints contain a relevant path. Run paired agent continuations from the same first request only if multiple distinct tasks pass that check. Keep trigger frequency and effectiveness after exposure as separate measurements.

## Frozen questions and scoring

### HTTPX

A synchronous uploader sends a POST with a Python generator yielding chunks of bytes. The entire body leaves the process. With automatic following enabled, a 307 reply then causes a failure before a second complete upload, whereas a 303 reply works. Trace both paths through this package. What causes the failure, and how does the 303 path avoid it?

Each item earned one point.

- The original generator is wrapped as IteratorByteStream when iterable content is encoded.
- The 307 keeps POST and reuses the same request stream.
- A first iteration sets the consumed flag. A subsequent iteration of a generator stream raises StreamConsumed.
- The 303 changes POST to GET and drops the original body/stream.

### Click

A command takes an output destination in text write mode with atomic updates enabled and default options otherwise. On a successful run it may skip producing output entirely. On another it writes once and then finishes. For an existing destination, explain when a file is opened, when readers see the new contents, and what happens for the special destination "-" during command cleanup. Trace the behavior through the package.

Each item earned one point.

- For a regular destination write mode defaults to lazy; conversion returns a LazyFile and arranges intelligent close on context cleanup.
- If the lazy file is never accessed, cleanup leaves the original destination intact; first write opens via the lazy wrapper.
- Atomic mode creates a temporary file in the same directory; close closes it and replaces the real destination via os.replace.
- Dash defaults to eager, maps to stdout with should_close false, and context cleanup flushes it without closing it.
