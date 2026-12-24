---
title: 0001 Keep ordinary navigation structural
---
# 0001 Keep ordinary navigation structural

**Status** Accepted for the five existing backend families. Verified paths remain experimental.

## Context

Project analysis can execute build logic. Even an installed analyzer needs
a host grant for the selected root. In the activation trials,
neither strategy answered an immediate cold path request on the first attempt.

## Decision

Keep the default MCP surface at orient and inspect. Start background
verification when the host selects an eligible, explicitly trusted project.
Only path inspection consumes verified calls. Report stale or unavailable
evidence explicitly and keep ordinary structural reads available.

## Alternatives

Automatic activation on tool discovery would bypass consent. Waiting for
a path request would lose the reading interval that let C#, TypeScript and
Python answer the first delayed request.

## Consequences

Trusted projects can spend CPU on paths nobody asks for. Rust may still
need retries. Measure first usable answers and idle cost before revisiting
the trigger.
