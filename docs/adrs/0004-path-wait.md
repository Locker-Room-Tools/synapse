---
title: 0004 Keep verified path waits cancellable
---
# 0004 Keep verified path waits cancellable

**Status** Proposed. The shipped server still answers immediately.

## Context

Repeated requests for a pending path add tokens to the agent's history.
A benchmark found that a bounded
wait saved calls. The synchronous version delayed unrelated reads on
the same connection by about a second in a concurrent read test.

## Decision

Keep adaptive client retries as the current recommendation. If the
server waits for publication, use a cancellable coroutine at the tool
boundary after closing the read snapshot. On publication, inspect again
with a fresh snapshot and recheck readiness. Return the original
unavailable response on expiry. Keep ordinary reads and stale replies
immediate and preserve both MCP signatures.

## Alternatives

Fixed 100 ms retries increased traffic. A synchronous wait delayed
cancellation and shutdown. Useful reading before inspection can hide
startup time without a mandatory delay.

## Consequences

The prototype kept adjacent reads responsive on one TypeScript fixture.
A waiting request still consumes resources. Test bursts, hung producers,
timeouts and cleanup before choosing a deadline or enabling this behavior.
