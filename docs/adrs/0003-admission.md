---
title: 0003 Validate source handles and call edges separately
---
# 0003 Validate source handles and call edges separately

**Status** Accepted for evidence validation.

## Context

A declaration can bind uniquely while the original use points elsewhere.
The shared replay observed
conflicts in Java for both calls and declaration-only uses.

## Decision

Check snapshot freshness, workspace bytes, unique declaration identity
and conflicting exact or scoped targets at the use. For a graph edge
also require a proven call role, enclosing owner, matching indexed site
and unique destination. Reject conflicting evidence. Preserve uncertainty
when only the source is available.

## Alternatives

Treating a handle as proof of invocation admits neutral references.
Requiring a graph edge before reading source would discard useful
PHP definition results.

## Consequences

Source lookup can precede graph support. The provider remains responsible
for dispatch and build membership. A successful binding cannot prove
that a runtime autoloader would select the same file.
