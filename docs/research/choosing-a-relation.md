# Choosing a relation after the first orientation

## Natural first queries

Eight behavior questions were frozen with 26 target declarations and four answer criteria each on public CPython commit 203e49aa3fbde9afa8521208552a27b971873621. A separate fresh Codex CLI session saw each question and the project name, selected its first Synapse orientation terms and received no source before that decision. The released Synapse 0.6.4 tool schema and a local index were used for replay. The model was gpt-6.2-sol at low effort.

Every orientation included a primary handle for at least one accepted definition. Of the 26 target declarations, 24 had handles in the index. The two missing declarations were in Lib/venv/__init__.py; the snapshot index omitted Lib/venv and the default ignore list includes venv. Counting any accepted handle does not imply that the response answered all parts of a question.

The preregistered route required a complete primary miss followed by an accepted relation endpoint in a batch inspection of the first three primary handles. Zero fresh tasks qualified. In a separate check for still-missing parts of the answer, those batch inspections exposed no accepted relation handles beyond the primary and weak matches already shown.

## Retrospective continuation

A previously frozen bulk-save question on EFCore.BulkExtensions (725715ba8e6fddff964643a35e80a719e1928c11) had zero primary and weak hits. Inspecting its first three matches exposed SaveChangesAsync as an incoming member-access reference to two selected properties. Its handle appeared only in relation entries. A new session received the original question and both tool responses. Its first action inspected that handle and returned the source. It took six subsequent tool calls and six model requests to complete the task. This single replay establishes one observed route and does not measure typical follow rates or a cost advantage.

## Controlled handle-removal check

Two CPython tasks provided controlled opportunities. In task ID order, the first qualifying non-target primary symbol was inspected in isolation. Its inspection had to contain an accepted, source-readable handle only in the four relation groups. The first two qualifying tasks were taken. A full arm received this single inspection. A paired arm received the same payload with only the target endpoint handle removed; both retained its name, location and evidence. The two arms started fresh sessions and had the same tools, standard orient-first guidance, and read-only shell. Order was counterbalanced.

| Task and supplied edge | Calls (full / removed) | Model requests | CLI input + output tokens | Blinded score |
| --- | ---: | ---: | ---: | ---: |
| Logging, emit to prepare (callee) | 4 / 4 | 6 / 5 | 159,137 / 130,569 | 3/4 in both |
| unittest, _makeResult to run (caller) | 5 / 5 | 7 / 7 | 192,686 / 194,917 | 4/4 in both |

In all four continuations the agent chose another orientation first. That response supplied the target handle again, and the next inspection returned the target source. Neither full session directly followed the handle from the seeded inspection before it reappeared. The grader saw anonymous answers, questions and rubric. Both logging responses omitted locking around emit. These two pairs provide no basis for expanding relation output by default. The preset starting point and orient-first instructions limit generalization. CLI totals include cached input and exclude the judge.
