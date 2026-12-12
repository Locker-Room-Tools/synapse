# C2 · A unique prefix can change targets

2026-12-12 · Synapse renderer `56e9c72`, source archive `b6ee279`.
Keep the full handles. Reject bare prefixes even when the current snapshot
contains only one match. A previous client can hold a unique prefix for A,
skip an intermediate snapshot with a collision and then receive B. Rejecting
ambiguous lookups alone only protects the intermediate snapshot.

Use the [pinned index setup](STATUS.md#reproduce) and run this read-only
projection from the repository root. The query simulates changes to the set
of declarations by filtering actual indexed rows. It does not modify the
index or exercise the live watcher.

```sh
. .ai/env.sh
export SYNAPSE_NO_IGNORE_BOOTSTRAP=1
db=$(PYTHONPATH=src python -c 'from pathlib import Path; from synapse.core.workspace import db_path; print(db_path(Path(".ai/pinned-synapse").resolve()))')
sqlite3 -readonly "file:$db?immutable=1" <<'SQL'
SELECT length, count(*) - count(DISTINCT substr(handle, 3, length))
FROM symbols CROSS JOIN (SELECT 4 AS length UNION ALL SELECT 5 UNION ALL SELECT 11)
GROUP BY length;
WITH snapshots(step) AS (VALUES(1),(2),(3))
SELECT step, count(*), CASE count(*) WHEN 1 THEN min(name) ELSE 'ambiguous' END
FROM snapshots, symbols
WHERE substr(handle,1,6)='s_5V8Y'
  AND ((step<=2 AND name='gold_workspace') OR (step>=2 AND name='compact_context'))
GROUP BY step;
SQL
```

Among 3,779 handles, four digest characters yielded one duplicate.
Five and eleven yielded zero on this snapshot. The second query on the
four-character pair returned the following rows.

```text
1|1|gold_workspace
2|2|ambiguous
3|1|compact_context
```

The two full handles are `s_5V8Y-FCq77-q6ij3Xa3Bjw` and
`s_5V8YsYxShrOCYpUFQWn5-w`. This counterexample establishes the failure
mode of a prefix-only decoder. It does not estimate eleven-character
collision frequency. Compare a response-local legend of full handles with
numeric IDs that require a digest of the original sorted handle set. Charge
the legend or digest on every response, reject stale digests on follow-up
and account separately for the cost of rebuilding the mapping.
