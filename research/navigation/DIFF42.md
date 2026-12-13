# Cycle 42 · Resuming indirect paths in Git reviews

The [offline review](change_impact.py) cut estimated reply tokens by
26.1% over [cycle 41](DIFF41.md) on the same fourteen reviews. Reusing
compact sites and groups let all selected lines and paths fit in one
batch after each compact reply. A separate four-row review exercised
the path cursor. No MCP changes.

## Replaying a review

Use a quiet checkout, the same base and the snapshot from `--compact`.
Start with zero-based symbol rows. Pass `next_paths` back alone after
the snapshot to resume all requested rows in order.

```sh
python -m research.navigation.change_impact . --base HEAD --compact
python -m research.navigation.change_impact . --base HEAD --review "$snapshot" 0 1
python -m research.navigation.change_impact . --base HEAD --review "$snapshot" "$next_paths"
```

- The batch uses the compact `site_fields` and `group_fields`. Start
  with the compact groups. Form a site table from compact `direct`
  then `indirect` witnesses, keeping each distinct
  `[caller, line, group]` once in first-seen order. Skip unverified hints.
- When a page includes `site_start` and `group_start`, check them
  against the current table lengths. Append its groups and sites.
  Resolve each row's `indirect` paths against the accumulated tables
  by zero-based index. Keep tables for one batch and its path pages.
  Restart from the compact reply if context is lost. The single-row
  `--follow` format stays unchanged.
- Resume source separately with [line selectors](DIFF41.md).
  Path pages contain no changed source. They retain per-row traversal
  limits and remaining `indirect_omitted` counts. Null means no walk.
  A witness too large for a path page stops the stream with `path_gap`
  and a positive omission count. Later paths remain unseen.
- Each reply stays within 2,400 estimated tokens. A stateless cursor
  binds the ordered rows, consumed prefix length, compact reply and
  full candidate sequence via a digest. A changed snapshot or invalid
  cursor requires a fresh review. The digest checks consistency and
  provides no authentication.

## Paired replay

The [replay](review_replay.py) uses the [cycle 41 selection](DIFF41.md#paired-replay)
of up to two production functions or methods per patch, favoring known
indirect omissions. Both runs pay for the compact reply, the batch and
all required retries. Cycle 41 uses full row lookups for missing paths.
Count simulated calls and estimated output tokens, rounding characters
divided by four up per reply. Exclude input, verification and reasoning.

| Reviews | Rows | Calls | Tokens | Changed lines | Additional paths |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Original twelve](REVIEW37.md) | 21 | 24 → 24 | 17,222 → 14,632 | 211 | 153 |
| Holdout `c78710e` | 2 | 2 → 2 | 4,592 → 3,200 | 7 | 51 |
| Large `a1e2318` vs `d5abebe` | 2 | 4 → 2 | 8,573 → 4,632 | 65 | 97 |
| All | 25 | 30 → 28 | 30,387 → 22,464 | 283 | 301 |

The large review previously omitted 60 paths from its batch. All 97
additional paths now fit, cutting cost by 46.0%. The replay checked
every line number against owned changes and every line's bytes against
Git or disk. It matched the expanded paths in order against full
single-row results, including site lines and resolution evidence.
No repeated site or group entries appeared. These checks cover
projection fidelity within the bounded walk. They cannot establish
runtime coverage. The large patch has no independent change labels.

Separately, `--wide` takes the first four eligible rows of the large
patch. One batch returned 81 changed lines and 46 of 167 additional
paths. One path page recovered the remaining 121. Including the
compact reply, this cost three calls and 6,463 estimated reply tokens.
The returned cursor cost another 11 estimated tokens to send back.
This probe stays outside the paired totals.

## Reproduce

Use the [local histories](REVIEW37.md#reproduce) and run the first
replay command at `f9cabd8` for cycle 41 and again with this change.
Compare `batch_calls` and `batch`. The `baseline` column still counts
the older single-row and patch workflow. Each replay shares a fresh
index per revision. The CLI rebuilds per invocation. No latency claims.

```sh
export PYTHONPATH="$PWD/src"
python -m research.navigation.review_replay /path/to/ponytail /path/to/ohmyzsh
python -m research.navigation.review_replay /path/to/ponytail /path/to/ohmyzsh --wide
python -m pytest -q research/navigation
```

Next measure the cost of restoring lost tables and decoding the
references in real reviews before considering a public interface.
