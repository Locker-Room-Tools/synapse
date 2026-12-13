# Cycle 51 · Reusing a verified index for Git review

The [research server](review_mcp.py) now defers Git discovery and indexing
until the first valid request. The operator fixes the trusted POSIX checkout
and base at launch. The first call pins checkout state for the session.
Changes require a restart. Neither production MCP profile changes.

| Pinned review | First request from scratch | First request with donor | Recomputed follow-up | Cached follow-up |
| --- | ---: | ---: | ---: | ---: |
| a724be6 | 3,914 | 830 | 470 | 148 |
| 6a561db | 3,015 | 515 | 273 | 121 |
| 90e1e5b | 3,475 | 588 | 375 | 127 |
| 8150322 | 7,001 | 868 | 438 | 179 |
| 1f48e20 | 5,324 | 823 | 418 | 141 |
| a1e2318 | 11,113 | 1,692 | 1,137 | 257 |
| Median, ms | 4,619 | 827 | 428 | 144 |

All six first replies agreed byte for byte between arms. All repeated
source replies matched their recomputed equivalents. Times are indicative
on a shared macOS arm64 machine with Python 3.14.4. The corpus consists
of six historical Synapse revisions. It does not measure large donor
databases or a running writer.

## Reproduce

Run `python -m research.navigation.review51` in a checkout with the
[pinned commits](review_cases.py) available locally. The [runner](review51.py)
prepares a clean certified index of each revision and alternates which
arm goes first. Timings cover the review handler from initial Git
discovery to compact JSON. They exclude donor preparation, client
transport, server launch and tool discovery. The last two columns use
the donor arm, opening up to three declarations on the same page three
times each, with and without clearing the page. Report the per-review
median, then the median across reviews. This is a paired experiment
on the cycle 51 review implementation with cycle 50 language rules.

## Limits and safety

- The CLI still runs as described in [cycle 50](DIFF50.md). Use
  `--fresh` to skip donor lookup. The server requires a new destination
  under its temporary data root. A compatible source is copied using the
  [worktree verifier](../../src/synapse/core/indexing/worktrees.py).
  The source database is opened read-only. Verify metadata, grammar
  and extraction identity, and a physical or logical checksum.
  Missing or rejected seeds fall back to a clean private build.
  Always reconcile the copy against the current filesystem before use.
- Cache one page only while its distinct source buffers total at most
  4 MiB. This is a source threshold, not a process memory cap. On reuse,
  reread and hash the source and witness files against the private
  index and recheck the pinned Git state. Checkout drift invalidates
  the session. A page switch discards the old projection.
- [Tests](test_review_mcp.py) cover preflight rejection, read-only reuse,
  reconciliation of a changed file, a changed test witness with discovery
  held constant, stale cursors and real stdio. The [copy tests](../../tests/core/indexing/test_worktrees.py)
  cover mismatched stamps, destination collisions and additions/removals.
- The first review may still take as long as a full index build.
  The POSIX Git subprocess limits do not bound SQLite copying or parsing.
  Next measure a live donor, cancellation during initial indexing and
  very large checkouts. Windows process cleanup remains open.
