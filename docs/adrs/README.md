---
title: Architecture decisions
---
# Architecture decisions

Read [the architecture guide](../architecture.md) for current behavior.
These records explain which constraints shaped it.

| ID | Accepted decision |
| --- | --- |
| [0001](0001-activation.md) | Keep structural navigation available while trusted verification runs |
| [0002](0002-discovery.md) | Let each provider discover sites using its available evidence |
| [0003](0003-admission.md) | Validate source handles and call edges separately |
| [0005](0005-path-ownership.md) | Assign each verified path to one project |

## Proposed

- [0004 · Keep verified path waits cancellable](0004-path-wait.md)

Keep experiments and rejected hypotheses in [research](../../research/ROADMAP.md).
For a lasting decision, use the next four-digit number and a short title.
Include status, context, decision, alternatives, consequences and a link to
the evidence. A replacement should identify the record it supersedes and
explain which constraints changed. Acceptance alone says nothing about
which languages ship.
