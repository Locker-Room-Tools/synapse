# Cycle 77 · Voluntary compact triples

## Fixed design

Base `9fbfd33` restored numerical task order and the cycle 68 assignments.
The baseline accepts two plain selectors in compact mode. The candidate
also accepts three. The MCP description changes “exactly two known symbols”
to “2-3 known symbols”. The default mode, focus rules, line and continuation
restrictions, size limit and one-hop projection stay fixed.

[Ten questions](trial77.py) cover Python, Go, Rust and C#. Tasks 1–4
supply three handles for source verification, 5–6 require listed siblings,
and 7–10 start with a free orientation. The first three questions are new.
The agents see the question, both schemas, server instructions and any
supplied handles. They choose how to inspect and have up to six evidence
requests including reads. Only the free starts require an initial search.

Run the [fixed paired protocol](CODEX_AB.md#fixed-paired-blocks) with
`RC4_SRC` pointing to the cycle 76 src directory. Use `trial77` for
`prepare`, sessions a–d, `blind` and `join`. Both models use high effort
in fresh sessions. Sol (`gpt-6.2-sol`) uses a/b, Astra (`gpt-6.3-astra`)
uses c/d with reversed assignments. Each solver sees each task once and
alternates between variants. Separate the two blocks. Their task sets
overlap and model choice is coupled to assignment direction.

Count canonical requests, replies and submitted answers with `o200k_base`.
Setup counts once per task. Exclude shell wrappers, solver instructions,
receipt messages, repeated history, reasoning and judge work. These are
visible exchange tokens. Calls count evidence requests after setup.

## Agent results

All 40 attempts followed numerical order and replayed byte-for-byte before
judgment. An independent `gpt-6.1-terra` xhigh judge scored anonymized facts
against the [key](TRIAL77_KEY.md). The harness checked ordered sites. A
separate audit matched all 108 submitted lines to returned text and the
frozen source files.

| Metric | Sol baseline | Sol candidate | Astra baseline | Astra candidate |
| --- | ---: | ---: | ---: | ---: |
| Ordered sites | 10 | 10 | 10 | 10 |
| Behavior | 10 | 10 | 10 | 10 |
| Joint successes | 10 | 10 | 10 | 10 |
| Evidence calls | 22 | 20 | 18 | 19 |
| Orientations | 5 | 5 | 5 | 5 |
| Inspections | 16 | 14 | 12 | 12 |
| Compact triple attempts | 2 | 3 | 0 | 8 |
| Reads | 1 | 1 | 1 | 2 |
| Errors | 2 | 0 | 0 | 0 |
| Setup | 14,757 | 14,777 | 14,757 | 14,777 |
| Evidence replies | 25,834 | 23,934 | 22,273 | 19,089 |
| Requests | 1,167 | 1,015 | 935 | 974 |
| Answers | 878 | 870 | 841 | 846 |
| Visible exchange | 42,636 | 40,596 | 38,806 | 35,686 |

| Task | Sol tokens | Sol calls | Astra tokens | Astra calls |
| --- | ---: | ---: | ---: | ---: |
| UUID version bits | 3,248 → 3,236 | 1 → 1 | 3,253 → 3,112 | 1 → 1 |
| pflag count | 2,637 → 2,506 | 1 → 1 | 2,633 → 2,505 | 1 → 1 |
| HTTPX redirect | 3,176 → 3,172 | 1 → 1 | 3,171 → 2,476 | 1 → 1 |
| Click cleanup | 3,620 → 3,004 | 1 → 1 | 3,624 → 3,000 | 1 → 1 |
| Click sibling | 6,227 → 6,406 | 2 → 3 | 5,183 → 4,997 | 2 → 2 |
| HTTPX sibling | 4,199 → 4,201 | 2 → 2 | 4,480 → 4,469 | 3 → 3 |
| base64 helpers | 4,355 → 4,354 | 2 → 2 | 3,983 → 3,034 | 2 → 2 |
| UUID marshaling | 3,630 → 3,639 | 3 → 3 | 3,541 → 3,429 | 3 → 3 |
| NodaTime seconds | 6,197 → 5,485 | 5 → 4 | 4,619 → 4,463 | 2 → 3 |
| Serilog stack | 5,347 → 4,593 | 4 → 2 | 4,319 → 4,201 | 2 → 2 |

**Adopt opt-in compact triples** in `6685644`. Both models retained
10/10 joint accuracy per arm. Neither selected a compact triple for
the sibling controls. On source verification with handles supplied,
Sol chose two compact triples in four candidate tasks and Astra chose
four. On free starts they chose one and four respectively.

- **Sol** saved 4.78% of visible tokens. Calls fell 22 → 20. Both failed
  baseline requests asked for three symbols in compact mode, once on
  NodaTime and once on Serilog. Both agents recovered. The sessions had
  seen the other variant earlier, so instruction carryover is plausible.
  Excluding both tasks leaves 31,092 → 30,518 tokens (1.85% less).
  On Click the candidate reopened a specific anchor with structure focus
  before selecting its sibling, adding one request.
- **Astra** saved 8.04%. Calls rose 18 → 19. The extra call was a 17-line
  manual read of Duration.cs containing MaxDays and MinDays. Both
  inspections already exposed the upper-bound formula and neither
  returned those constant definitions. Both answered correctly.
  Even including the read, that task cost 4,619 → 4,463 tokens.
- **Fixed reconstruction** of the 11 successful compact triples using
  ordinary inspection on the same selectors gave 17,765 → 12,929 reply
  tokens (27.22% less). None of the 102 omitted handle occurrences was
  used in a subsequent inspection on those routes. This estimate covers
  those replies only. It cannot be added to the per-model savings.

The trial measured schema-guided behavior on a small repeated task set.
The packaged workflow text was updated separately to document the accepted
arity. It was outside the gateway. Retain the full default for navigation
that depends on surrounding declarations.

## Replay checks

Reissue the recorded three-symbol inspections with source or default
focus from cycles 68, 69, 70, 72 and 76 on frozen local indexes. Use the
current engine for both versions. Keep the same ordered handles and
replace the original focus with compact mode. These logs exclude the 40
cycle 75 calls used in the original [prototype](TRIAL76.md#three-symbols).
Projects and questions overlap with earlier trials.

| Source logs | Calls | Ordinary replies | Compact replies |
| --- | ---: | ---: | ---: |
| 68 | 11 | 19,333 | 16,241 |
| 69 | 17 | 35,536 | 26,297 |
| 70 | 3 | 4,317 | 3,222 |
| 72 | 26 | 46,590 | 35,089 |
| 76 | 9 | 13,705 | 8,827 |
| **Total** | **66** | **119,481** | **89,676** |

**24.95% fewer reply tokens** on fixed actions. The selected handles,
paths, source objects and all four relation groups including sites matched
after resolving file indices. None of the 592 removed handle occurrences
(counted once per reply) appeared in a later inspection on these routes.
These checks cannot establish whether an agent would choose a different
route with fewer declarations.

Time core inspection on 25 distinct ordered requests after one warm pass.
Alternate execution order by query and pass. Across five passes the median
change in total process CPU was −24.06% (−26.05% to −17.68%).
Median elapsed p95 moved 2.345 → 2.399 ms using the nearest rank.
Another run measured −25.52% CPU. No consistent latency gain established.

All 122 existing inspection replies from cycles 75 and 76, including 32
compact pairs, reproduced byte-for-byte through both MCP implementations.
The serialized two-tool schema costs 741 → 743 tokens. The trial counts
that increase in setup.
