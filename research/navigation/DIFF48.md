# Cycle 48 · Batch Git hunks across verified files

One directory comparison replaced 32 individual Git diffs on the
[cycle 47 control](DIFF47.md). The median warm review fell from 934 to
385 ms and all eight pairs improved. A four-file review gained less.
The [review runner](change_impact.py) remains offline and requires a
trusted, quiet POSIX checkout.

## Warm wall time

| Checkout | Git commands before → after | Median ms before → after | Median paired change | Faster pairs |
| --- | ---: | ---: | ---: | ---: |
| `6a561db` against its first parent | 20 → 17 | 340 → 314 | −28 ms | 6/8 |
| 32 one-line modules | 48 → 17 | 934 → 385 | −565 ms | 8/8 |

Both cases used 14 discovery commands across two passes, two commands
for historical blobs and one hunk comparison. Git stdout grew slightly
with the numbered paths, from 249,653 to 249,685 bytes and from 27,104
to 27,448 bytes respectively. Each pair produced identical reports,
compact replies including cursors, source maps and indirect paths.

Use the same checkout and read-only index for each pair. For the second
case, commit `mod00.py` through `mod31.py` with `def f00(): return 1`
and corresponding names, then change each return to 2 without staging.
Compare `change_impact.py` and `review_git.py` at `3b55491` with this
revision in the same interpreter. Count `Git.run` calls and output bytes.
Time fresh `Details(python_sources={})`, `impact` and `compact` together.
Discard one warm-up pair and alternate which runs first for eight pairs,
starting with the baseline. The CLI still indexes on every invocation.

Measured on an Apple M4 running macOS with Git 2.54.0, Python 3.14.4,
tree-sitter 0.27.0 and local language pack 1.28.1. Concurrent work made
wall time noisy. The slowest candidate reviews took 377 and 506 ms.
One four-file pair tied to 0.1 ms and one regressed by 14 ms.

## Accuracy and reply cost

The [replay](review_accuracy.py) printed identical summaries before
and after batching. Costs round characters divided by four up per
reply or selector. The six [pinned reviews](review_cases.py) still
recover **19/22 strict paths**. Two factory leads and one direct
name hint at `6a561db` remain unverified.

| Scope | Lines matched | Calls | Reply tokens | Selector tokens |
| --- | ---: | ---: | ---: | ---: |
| Six reviews, original 28 rows | 317/317 | 13 | 20,528 | 107 |
| Six reviews, all 37/37 declarations | 416/416 | 17 | 25,031 | 219 |
| Mixed checkout, all 15/15 declarations | 74/74 | 4 | 2,878 | 45 |

An additional four batches of 32 random byte pairs matched the baseline
line sets on both sides for 128/128 pairs. With `Random(48)`, generate
each side by drawing `randrange(1, 48)` lines via `choices` from
`a`, `b`, `a`, `@@ -1 +2 @@`, `diff --git a/old/0 b/new/0`, a carriage
return, byte FF and the empty string, each ending in LF. Append a
`choice` of empty bytes or `last` without LF.

## Bounds and consistency

The [Git reader](review_git.py) compares old blobs and verified current
bytes in temporary directories under matching numeric names. Original
paths never enter these patch headers. Rename detection is disabled for
this comparison. Original checkout discovery still pairs renames.
Unchanged pairs and empty sides skip the subprocess. The parser checks
the set of file numbers and hunk ranges before expanding each file's
coordinates. A missing, duplicate or mismatched file header makes the
entire batch a gap. A bad hunk range affects its own file.

The reader estimates patch space from bytes, line counts and possible
separated hunks. It splits between whole files. The 4 MiB stdout cap
still applies to every command, including an oversized singleton. The
64 MiB total and shared ten-second Git deadline remain in force. A
page holds up to 32 pairs of 512 KiB per side. Buffering verified
inputs, normalized copies and patches adds memory. Peak memory was
not measured.

The [tests](test_change_impact.py) exercise batch framing, output
overflow, repeated headers, CRLF and missing final newlines. In five
additional runs per target, a concurrent writer repeatedly replaced
a selected or omitted file with same-length edits. It started after
the two selected inputs were verified and made at least three atomic
replacements before Git compared them. It continued with a 2 ms pause
between replacements until review ended. All ten reviews rejected
the changed checkout.

```sh
PYTHONPATH=src python -m research.navigation.review_accuracy
PYTHONPATH=src python -m pytest -q research/navigation
PYTHONPATH=src python -m pytest -q research/navigation/test_change_impact.py -k sustained_edits
```

These checks cannot establish an atomic snapshot. A transient edit
between observations or a write after the last check can escape.
Omitted files still rely on metadata unless selected or cited.
Next measure memory and batch splitting on large patches and test
a portable bounded subprocess reader before considering MCP exposure.
