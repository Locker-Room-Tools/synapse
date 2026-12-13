# Cycle 50 · Git review over stdio

The [research server](review_mcp.py) lets an MCP client navigate changes,
open changed lines and follow candidate tests. Neither shipped profile
registers this tool. Run it from a development checkout on POSIX with a
trusted, quiet repository and trusted Git configuration.

```sh
python -m research.navigation.review_mcp /absolute/path/to/repo --base HEAD
```

The operator fixes the root and base at startup. The server checks Git
state before and after a single private build, suppresses ignore-file
bootstrap and keeps its SQLite index in a temporary data directory.
It starts no watcher. Normal shutdown removes the directory. Startup
work includes a full build and can exceed a client's handshake timeout.
The [Git reader's limits](DIFF49.md) apply per inspection of Git state,
not to indexing or total process lifetime.

## Client contract

1. Call `synapse_review()`. The result compares the checkout to the
   base, combining staged, unstaged and visible untracked changes.
   Read the field names in `coverage`. Array references are zero-based.
   Follow `next_files` or one value from `next_symbols` as `page`.
2. Keep that page argument and supply its `snapshot` plus 1–8 string
   selectors. For example, `["0","2"]` opens changed lines on both sides
   of two declarations, with additional indirect witnesses when available.
   Use `["0:after:42"]` for line 42 of row zero in the new source or
   `["0:before:42"]` for the old side. The line must have changed.
3. For more paths, pass the returned `next_paths` as the sole selector.
   Each reply has local site and group tables. Only current exact or scoped
   calls support walks. Unverified hints never establish paths. Removed
   symbols can lack a current endpoint.

Each call serializes one JSON string. The projector reserves 64 estimated
tokens for coverage and the partial-result flag. The final wire check
bounds the string to 9,600 ASCII characters. Every page is partial by
design. Revalidate checkout state and witnesses on every request under
a process lock. Restart after edits. Git metadata, stamps and witness
hashes detect drift but cannot provide an atomic filesystem snapshot.
Use a normal checkout without external Git directory or index overrides.

## Checks

- The [stdio test](test_review_mcp.py) uses a real MCP client and checks
  the tool schema, direct calls, another declaration page, page-specific
  snapshots, deep source, stale input, repeated replies, bounded output
  and rejection after mutation. No managed integration is required.
- The [six pinned reviews](review_accuracy.py) gave byte-identical output
  at the original offline budget. Repeating the projections with
  `compact` and `review` bound to 2,336 estimated tokens preserved 37/37
  declarations across pages, 416/416 changed lines and 19/22 strict
  paths. These are replay checks on the underlying projection. The
  separate factory experiment remains unavailable through stdio.
- On macOS arm64 with Python 3.14.4, change all 65,536 single-character
  body lines inside one triple-quoted string from a to b. Startup through
  the first stdio reply took 742 ms. Twelve requests for
  `0:after:65538` returned identical 279-character replies. Median
  round trip was 281 ms (218–331 ms), including Git rediscovery and
  validation. Timing is indicative on a shared machine.

Next measure repeated requests on real multi-file reviews and bound
initialization time. Keep Windows disabled until subprocess tree cleanup
is verified. Require a separate decision on profile and refresh semantics
before exposing Git review in the installed server.
