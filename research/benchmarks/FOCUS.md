# Inspection focus · 2026-12-12

[Replay](focus.py) on the [Synapse snapshot](../engine/SQL.md#inputs)
with the integration implementation through `494a46b`. The control omits
the focus parameter. Each arm uses the 2,400 estimated token budget and
the same initial handles as the [engine replay](../engine/replay.py).
The script checks every response against the 9,600-character limit.

```sh
python -m research.benchmarks.focus .ai/pinned-synapse
python -m research.navigation.known_sites .ai/pinned-synapse
python -m research.navigation.known_sites .ai/vscode-pin/src/vs/base
```

Use the data directory of each pre-indexed workspace. The scripts use
SQLite backups. Run on the frozen sources. A nonmatching file hash makes
the navigation check fail.

## Evidence per initial request

Totals for 232 individual requests and 77 consecutive triples on Synapse.
Each row compares a different quantity. Calls and references count use
sites. Structure counts visible children and non-import siblings. A
larger count alone does not establish relevance or answer quality.

| Priority | Measure | Singles default → focused | Triples default → focused |
| --- | --- | ---: | ---: |
| source | Head lines | 3,552 → 4,035 | 3,160 → 3,545 |
| callers | Incoming call sites | 1,746 → 2,127 | 1,731 → 1,741 |
| callees | Outgoing call sites | 1,157 → 1,314 | 1,134 → 1,154 |
| impact | Incoming calls and neutral references | 1,746 → 2,127 | 1,731 → 1,741 |
| structure | Children and non-import siblings | 628 → 2,078 | 514 → 2,040 |

No selected anchor disappeared. This Python sample has no visible
neutral incoming references. A fixture with both usage kinds checks
the distinction between callers and impact. Structure reduced visible
imports from 1,741 to 327 on singles. On triples it also reduced source
lines from 3,160 to 2,335 and total relation sites from 2,873 to 2,701.
Choose focus for a specific need. More evidence can increase cost even
at the same cap. Singles used 847,695 response characters by default and
891,943 with caller priority.

## Reading to a target

Reuse the [64 known sites](../navigation/STATUS.md#cycle-2--direct-inspection-in-the-current-snapshot).
For sequential reading, request the caller and follow each continuation
until the target appears. Only the first request can set source focus.
The target line serves as the stopping condition. Direct opening supplies
the coordinate up front. Each path must match the source line on disk.

| Sites | Default requests | Source requests | Direct requests | Default characters | Source characters | Direct characters |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Synapse head | 16 | 16 | 16 | 51,994 | 51,994 | 10,910 |
| Synapse distant | 32 | 17 | 16 | 108,550 | 98,642 | 10,917 |
| VS Code base head | 16 | 16 | 16 | 52,685 | 52,652 | 9,318 |
| VS Code base distant | 32 | 20 | 16 | 118,474 | 110,370 | 10,966 |

All 64 targets matched. Source priority reduced the 96 sequential
requests to 69. Opening by line took 64 and omitted the graph. The
sample deliberately contains 32 distant sites. It excludes discovery,
agent reasoning, message overhead and the cost of recovering lost context.
A held-out task benchmark is still needed for end-to-end conclusions.
