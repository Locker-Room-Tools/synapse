---
name: synapse-code-context
description: Use Synapse for code navigation, architecture, flows, impact, definitions and references before grep or file reads.
---

# Synapse Code Context

Use Synapse before shell exploration.

## Default workflow

plan → orient → inspect → follow relations → close gaps → synthesize

## 1. Plan

Cover each material clause and requested deliverables, including risks.
Merge overlapping facets (typically 3–7).

Track each facet as verified, partial, or missing, and record its best
evidence (file:line) when first seen. A verified facet stays closed.
Keep this ledger through replanning and final-answer planning.

For cross-cutting questions, prefer anchors from different relevant
architectural layers.

## 2. Orient

Use `synapse_orient` with 4–8 discriminative terms.

- terms come from the request, framework, or previous Synapse results;
- don't invent repository symbols;
- don't path-scope prematurely;
- refine once when orientation is weak or crowded;
- when most terms return unmatched, refine with path fragments from
  files already seen, not more invented names.

## 3. Inspect

Inspect 2–3 diverse production anchors with `synapse_inspect`.
For calls use `mode="path"` on `[start,end]` or `[start,via,end]`.
Check `limits_hit`. Add `focus="source"` for POSIX excerpts.
For 1–3 symbols, `mode="compact"` skips hierarchy and siblings.
Optional `focus="source"`.

Decode endpoints by `group_fields`, sites and hypotheses by `site_fields`.
`null` means unknown. Prefer production symbols unless tests are relevant.

## 4. Follow relations

Follow returned handles only to close a specific open facet.
For `call_sites`, choose by source order and pass one returned `id` alone
in `symbols`. If it is stale, inspect the caller again for fresh IDs.
Do not inspect the same handle twice for the same evidence. For an unseen
use, try `synapse_inspect(symbols=[containing_handle], line=use_line)`.
Add `mode="snippet"` for a Python call. If ambiguous, choose `column`
from `columns` (1-based UTF-8 bytes) or use the line window. Refresh sites after edits.

## 5. Close gaps

For each partial or missing facet, make one targeted closing attempt
using a continuation token for truncated source, a relation handle,
refined orientation or narrow shell fallback. Requested deliverables
allow one further facet-scoped attempt. Then stop investigating that
facet and report verified or unresolved.

## 6. Shell fallback

Use shell only when Synapse cannot establish the required evidence.

- read beyond a truncated source slice when no continuation token was
  offered;
- find an exact configuration string or local value;
- inspect generated files or unsupported syntax;
- close a dynamic-dispatch gap that indexed relations cannot establish.

Never:

- start with broad grep;
- reproduce the whole investigation;
- reread ranges Synapse already returned;
- use shell to upgrade heuristic relations into proven relations.

## 7. Evidence semantics

- `exact`/`scoped` = structural evidence
- `unique-name` = heuristic
- `ambiguous`/`unresolved` = hypothesis
- empty relations != proof of absence

See [evidence semantics](references/evidence-semantics.md) for coverage and call-kind
details.

## 8. Reliability claims

A reported risk is either a verified failure path or an explicitly
unresolved hypothesis. Both are valid deliverables; never bridge the
gap between them with plausible inference.

A risk is verified only when read evidence names the initiating state
or fault, the code path that permits it, the guard or recovery path
that fails to eliminate it, and the observable outcome. If any step is
unread — for example the guard sits beyond a truncated slice — fetch
the offered continuation or label the risk an unresolved hypothesis
instead of completing the chain by assumption.

Treat each requested risk as its own ledger facet with its own closing
attempt: inspect the guard, probe, or recovery path it depends on
before selecting it. Prefer a verified chain over a striking claim you
could not verify.

## 9. Synthesize and stop

Stop when every facet is verified or unresolved. Write the answer from
the ledger, not from the most recent payloads: account for every facet
or mark it explicitly unresolved, connect flow stages in execution
order, and give each claim only the evidence strength actually held.
This is a review of evidence already held, not a reason for more tool
calls.

Clearly distinguish:

- verified evidence;
- structural inference;
- unresolved evidence.
