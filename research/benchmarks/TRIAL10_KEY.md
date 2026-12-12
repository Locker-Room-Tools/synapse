# Cycle 10 · Branch questions and blind judge key

Use the [frozen roots](CHAINS.md#reproduce). Give the solver only the
question and shared instructions. Give the judge the anonymous answers,
questions and this key. These four new questions target known failures
of first-route selection. The maintenance pair also appeared in cycle 8.
They are held out of the 64 fixed questions and selected deliberately
for this trial. They cannot estimate how often alternative routes help.

Apply the [cycle 8 rubric](TRIAL8_KEY.md) independently per answer.
Award one point for the directed route through the scenario's helper,
one for all requested behavior, one for both invocation citations with
sound evidence claims. Allow narrow ranges and equivalent wording.
A source citation can support behavior. An indexed edge alone cannot
prove a condition ran. List deductions with reasons.

## py_maint

Trace ensure_watch_daemon to request_watch_stop when a relation index is
missing. Compare a busy watch lock where maintenance clears after reading
status with two busy iterations where maintenance persists and the same
running live PID remains. Assume no timeout, no prior requests and a
successful first stop request. How many stop requests are issued, and
with what argument?

- Route through `_install_missing_relation_index`.
- The post-status recheck returns before requesting a stop if maintenance
  clears. Otherwise the loop issues one request with `expected_pid=owner.pid`
  and records that PID. The second busy iteration skips the same PID.
- `src/synapse/core/watch/daemon.py:155,137`. See lines 126–141 and 154–155.

## py_list

Trace write_entry to _ensure_mapping in cli/config_codecs.py for a list-shaped
target with key path ("a", "b") and empty data. What path reaches the mapping
helper, where does the entry land, and what if b already contains {}?

- Route through `_ensure_list`.
- The helper passes the parent path `("a",)` to `_ensure_mapping`, creates
  the missing list at `data["a"]["b"]` and the writer appends the entry.
  An existing dictionary at b raises ValueError before insertion.
- `src/synapse/cli/config_codecs.py:103,172`. See lines 97–108 and 159–181.

## ts_fuzzy

Trace doScoreItemFuzzy to doScoreItemFuzzySingle in common/fuzzyScorer.ts
with no full path identity match and two query pieces. What if the first
piece yields NO_MATCH? How many pieces are scored, and what returns?

- Route through `doScoreItemFuzzyMultiple`.
- Two pieces select the multi-input branch. The first score of `NO_MATCH`
  returns `NO_ITEM_SCORE` immediately. Only one piece is scored.
- `common/fuzzyScorer.ts:470,483`. See lines 463–488.

## ts_icon

Trace triggerClickAnimation to createOverlay in
browser/ui/animations/animations.ts for FloatingIcons. Compare calls with
and without an icon. What vertical bounce and duration apply?

- Route through `triggerFloatingIconsAnimation`.
- With an icon the handler creates the overlay and bounces the element
  with `translateY: [0, -6, 0]` over 350 ms. Without an icon it breaks
  without this handler, overlay or bounce.
- `browser/ui/animations/animations.ts:486,231`. See lines 230–237 and 484–488.
