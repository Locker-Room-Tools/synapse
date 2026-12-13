# Cycle 49 · Peak memory and Git subprocess limits

The [offline runner](change_impact.py) cut median peak Python RSS from
**902.9 to 92.9 MiB** on 32 nearly 512 KiB Python files with four-byte
lines. It recovered the same compact reply in every completed comparison.
The [six pinned reviews](review_accuracy.py) still recover 37/37
declarations, 416/416 Git lines and 19/22 strict paths. Keep the runner
offline on trusted, quiet POSIX checkouts.

## Large pages

Each case used a fresh Python process and the same previously built
read-only index for three runs per revision. The baseline was
[`f1c16fb`](DIFF48.md). RSS is the median high-water mark including
imports and any rejected runs. Git counts describe a completed review.

| Bytes per body line | Peak MiB before → after | Completed before → after | Hunk comparisons | Total Git stdout bytes |
| ---: | ---: | ---: | ---: | ---: |
| 1,024 | 168.6 → 95.8 | 3 → 3 | 11 | 50,293,336 |
| 8 | 510.5 → 92.3 | 3 → 3 | 32 | 54,550,040 |
| 4 | 902.9 → 92.9 | 2 → 3 | 32 | 58,744,152 |

The 1,024-byte case fit three files per batch, at most 3,142,998 bytes
of patch output. For shorter lines the allowance for possible separate
hunks forced singleton batches. The 1,024-byte case used 19 other commands.
The shorter rows filled each file more closely and required one more
blob batch because eight blobs plus framing exceeded 4 MiB. Python
peaked at 98.5 MiB across these nine candidate runs. Peak child RSS was at most 37.6 MiB, measured separately. Concurrent
work varied significantly. The four-byte candidate took 4.8–8.9 s and
one baseline run exceeded the ten-second deadline. Compact SHA-256
prefixes matched by fixture across successful runs.

Two-byte rows hit a different limit. After 31 successful comparisons,
Git had returned 65,549,992 bytes. The last 1,572,896-byte patch exceeds
the remaining 1,558,872 bytes before checkout revalidation. All three
baseline runs timed out after accumulating partial results, peaking at
835–1,214 MiB. The [Git reader](review_git.py) now rejects a shared
budget failure at the batch boundary. In four final trials one reached
the byte limit in 4.0 s and three concurrent-load trials hit the deadline
in 10.0 s after 16, 23 and 30 comparisons. All rejected without a
report, peaking at 82–91 MiB. A single oversized command can still be a
local gap when the shared budget is healthy.

The reader discards patch bodies after extracting hunk headers. One
byte per line marks changes while the smallest enclosing declarations
claim their lines. A contiguous run needs only a range. Sparse changes
use packed integers. A follow-up indexes raw LF boundaries lazily and
preserves CRLF and missing final newlines. A deep source request still
pays to scan up to that line. These measurements cover initial replies,
exclude indexing, and provide no hard process memory ceiling. Dense
declarations, large ASTs and repeated source requests need separate tests.

### Reproduce

On an Apple M4 with macOS, Python 3.14.4, Git 2.54.0, tree-sitter
0.27.0 and local language pack 1.28.1, create one checkout per width.
For `i` from 0 to 31, write `mod{i:02d}.py` with these bytes. Commit
the version with `letter = b"a"`, replace with `b"b"` and index once.

```python
start = f'def f{i:02d}():\n    return """\n'.encode()
end = b'"""\n'
row = letter * (width - 1) + b"\n"
source = start + row * ((524288 - len(start) - len(end)) // width) + end
```

Run `Details(python_sources={})`, `impact` against `HEAD` and
`compact(report, details.snapshot)` together. Sum successful `Git.run`
output lengths and count `--no-index` calls. Read `resource.getrusage`
with `RUSAGE_SELF` and `RUSAGE_CHILDREN`, dividing macOS `ru_maxrss`
by 1,048,576. Run the baseline first, then the candidate. Timing under
concurrent jobs cannot establish a speedup.

## Subprocess and consistency checks

A reader thread drains an unbuffered subprocess pipe in chunks up to
64 KiB and stops at one byte beyond the limit. The caller waits for
output and process exit against the same deadline. A real pipe test read
exactly 65,537 of 196,608 bytes with a 65,536-byte cap and recovered the
remainder in a second read. Three one-second deadlines rejected a stalled
writer, a child that closed stdout but stayed alive and an inherited pipe
held by a grandchild. The direct children were reaped. A one-million-byte
write against 128 bytes failed in 0.04 s. The existing 4 MiB command
and 64 MiB total caps remain unchanged.

The read loop no longer relies on selectable pipes. Process-group cleanup
still requires POSIX. Native Windows pipe behavior, descendant termination
and handle cleanup remain unverified. A descendant escaping the process
group could keep a reader alive. Process creation, cleanup and in-process
analysis can exceed the deadline. The [tests](test_change_impact.py)
also rejected sustained writes to selected and omitted files. Two
checkout passes and indexed hash comparisons cannot provide atomicity.
Transient changes between observations, late writes and omitted files
checked only by metadata remain risks.

The accuracy replay printed byte-identical summaries. The full six
reviews cost 17 simulated calls, 25,031 reply tokens and 219 selector
tokens. The mixed checkout recovered 15/15 declarations and 74/74 lines.
Two factory leads and one direct name hint remain unverified. Both sides
of 256 random pairs also matched the baseline line sets. With
`Random(49)`, draw eight batches of 32 pairs. Each side uses
`choices` with `k=randrange(257)` from LF-terminated `a`, `b`,
`@@ -1 +2 @@`, CR, byte FF, empty and `diff --git a/old/0 b/new/0`,
then append a `choice` of empty bytes or `last` without LF.

```sh
PYTHONPATH=src python -m research.navigation.review_accuracy
PYTHONPATH=src python -m pytest -q research/navigation
```

Before considering MCP integration, verify process-tree cleanup on
Windows and Linux, measure repeated deep source requests and bound
analysis work for dense declarations under concurrent reviews.
