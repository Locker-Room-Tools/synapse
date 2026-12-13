# Cycle 62 · Blind Codex comparisons

Run the [Codex protocol](CODEX_AB.md) on the [cycle 61 cases](TRIAL61.md)
with two paired blocks per experiment. Eight independent gpt-6.2-sol
sessions at high effort each saw the eight tasks of one family. A separate
gpt-6.1-terra judge at xhigh received shuffled questions and behavioral
answers with a [fixed key](TRIAL62_KEY.md). The gateway checked exact
locations separately. A joint success requires both checks. The eight
projects are the same in both blocks. Repeats measure consistency on
these tasks, not transfer to unseen repositories.

The path comparison starts after a path miss with the full two-endpoint
inspection. Numbered adds a decimal line number and a pipe before each
displayed line, including blank lines, in source windows and manual reads.
If an inspection would exceed its character budget, retain the original
reply. The lookup comparison changes only the representation of normal
orientation results, including follow-ups, with [shared candidate
fields](../navigation/ORIENT62.md). Neither experiment adds candidates
or changes the size limit. Original budget metadata is frozen during
these research projections. Count the resulting text independently.

## Mechanical source cost

Reuse the [6,849 original requests](../engine/INSPECT59.md#reproduce).
Match project and ordered handles against the [cycle 59 capture](../navigation/FALLBACK59.md).
Apply [numbered](trial62.py) to each full reply. Remove one generated
prefix per line and check equality of the decoded reply. All matched.
Each reply stayed within 9,600 characters. Counts use o200k_base.

| Language | Requests | Changed | Original | Numbered |
| --- | ---: | ---: | ---: | ---: |
| C# | 4,370 | 4,109 | 9,350,365 | 9,603,304 |
| Go | 59 | 59 | 86,471 | 90,657 |
| Rust | 2,420 | 2,420 | 4,672,028 | 4,915,749 |
| Total | 6,849 | 6,588 | 14,108,864 | 14,609,710 |

Line numbers cost an extra 3.55% on these fixed replies. The interactive
trial also charges for any changes in tool use.

## Paired agent results

All 64 sessions at the task level ended with an answer. The gateway
replayed the 167 evidence requests byte for byte before blinding. None
were rejected. Each row covers 16 decisions over the same eight tasks.
Tokens count canonical request actions and arguments, reply strings
including question wrappers, and submitted answers in o200k_base.
Instructions, shell framing, acknowledgments, private reasoning and
judge traffic are outside this measurement. These are visible exchange
tokens. No total model usage or billing estimate was available.

| Arm | Requests | Replies | Answers | Visible tokens | Calls | Manual reads | Locations | Facts | Joint |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Plain | 407 | 46,714 | 1,050 | 48,171 | 41 | 18 | 12 | 16 | 12 |
| Numbered | 427 | 47,979 | 1,060 | 49,466 | 42 | 19 | 16 | 16 | 16 |
| Normal | 495 | 32,294 | 832 | 33,621 | 43 | 5 | 16 | 14 | 14 |
| Compact | 474 | 29,427 | 799 | 30,700 | 41 | 3 | 16 | 14 | 14 |

| Block | Plain tokens / joint | Numbered tokens / joint | Normal tokens / joint | Compact tokens / joint |
| --- | ---: | ---: | ---: | ---: |
| 1 | 22,974 / 5 | 23,823 / 8 | 16,920 / 7 | 15,445 / 7 |
| 2 | 25,197 / 7 | 25,643 / 8 | 16,701 / 7 | 15,255 / 7 |

### Line labels

Numbering cost 2.69% more visible tokens overall. On the exact same
42 actions chosen by the numbered arm, unnumbered replies would have
cost 45,088 tokens versus 47,979 with labels (+6.41%). The actions
also differed between arms. Inspect calls stayed at six per arm.

The plain arm cited FastMember's CreateNew at line 62 instead of 64,
httparse's parse_headers_iter_uninit at 977 instead of 976, and
memchr's Searcher::new at 702 and 704 instead of 706. All four misses
involved locations viewed through manual reads. The gateway numbered
both inspections and manual reads. Only inspections belong to the
public navigation tools. The results cannot attribute the accuracy
gain to changing inspect alone. Leave that change offline. Next test
inspection-only labels with identical manual reads and a set of cases
whose decisive lines occur inside inspection windows.

### Shared orientation fields

Compact reduced initial reply tokens by 19.82% (10,836 to 8,688) and
visible exchange tokens by 8.69%. Fifteen of sixteen matched comparisons
cost less. Replaying only the candidate's actions under normal rendering
gave 32,538 reply tokens versus 29,427 compact (−9.56%). Thus the
representation saves tokens even holding tool selection fixed.

Both arms located every declaration. The judge marked all four answers
for ryu incomplete. They described the correctly formatted unspecified
value and the caller's duty to check, but omitted the explicit statement
that format_finite itself performs no finiteness check. Accepting that
implication would give both arms 16/16. In the first block a broader
follow-up after the imprecise formatfinite query cost the compact arm
159 extra visible tokens. The second block saved 126 on the same task.

The compact projection passed this paired lookup comparison with
neutral accuracy and lower cost in both blocks. The solver prompt in
both arms described the shared fields. Before changing the MCP contract,
test the actual agent-facing description and final budget metadata on
multi-file tasks. Keep the two experiments separate.
