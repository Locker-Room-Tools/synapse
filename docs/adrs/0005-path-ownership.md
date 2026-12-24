---
title: 0005 Assign each verified path to one project
---
# 0005 Assign each verified path to one project

**Status** Accepted for the opt-in Go and TypeScript implementation.
The default remains single-project selection.

## Context

A trusted root can contain several builds. A Java experiment
demonstrated isolated failures in a prototype. An audit
showed that the original selector and input capture both assume one manifest.
A previous grant must not silently authorize additional builds.

## Decision

Require a canonical root grant and explicit host approval of root manifests
for multiple projects. Reserve disjoint language scopes before probing tools.
Each project owns its monitor, generation and cancellation. Revalidate each
owner's inputs, including shared files. Signal all monitors before joining.

Resolve the endpoints and any waypoint in one read snapshot. Use one
owner for the entire verified path. Report unavailable for mixed, blocked
or partially claimed paths. Keep structural search for wholly unclaimed
languages. Preserve [admission checks](0003-admission.md) and both MCP tools.

## Alternatives

Automatic discovery could expand trust. Choosing the first ready provider
would make ownership depend on timing. Combining graphs would allow a path
across builds without evidence that they belong together.

## Consequences

Overlapping language claims block both owners. Independent owners can
continue working. Require a real Go and TypeScript stdio replay before
rollout. Java support and external configuration remain separate decisions.
