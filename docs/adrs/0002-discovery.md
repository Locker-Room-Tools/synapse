---
title: 0002 Let providers discover sites independently where possible
---
# 0002 Let providers discover sites independently where possible

**Status** Accepted as an onboarding strategy.

## Context

The five-provider audit
found three distinct dependencies. Go, C# and TypeScript could publish
before shared binding. Python used syntax to select candidates. Rust
needed indexed caller coordinates to confirm calls.

## Decision

Let the language tool resolve names, overloads and active build inputs.
An adapter can start with a known position and an exact destination.
Document how sites are discovered and when the index becomes necessary.
Keep freshness and [admission](0003-admission.md) in Synapse.

## Alternatives

Requiring a structural resolver up front duplicates work for providers
that already identify destinations. Moving every provider to early
discovery would change Rust without a repeatable first-answer gain in
the second crate replay.

## Consequences

A point lookup does not demonstrate repository coverage. Each provider
needs controls for missing sites and changed build inputs. Rust keeps
its current selector.
