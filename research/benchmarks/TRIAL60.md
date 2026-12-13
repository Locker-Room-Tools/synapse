# Cycle 60 · What agents read after the first reply

Keep both endpoint windows in the next path experiment. Dropping the
destination saved 1,219 tokens up front and cost 1,205 more on follow-ups.
The resulting 14-token difference across six questions is too small to
choose a format. Exact-name orientation merits a separate trial when the
agent already knows the spelling. Neither experiment changes the tools.

## Design

Five isolated GPT-6.1 Terra reviewers at xhigh each worked through six
tasks with a logged local CLI. The questions differ from the twelve
cycle 59 reading exercises. These projects and underlying paths were
already in the mechanical replay. This checks interactive follow-ups on
familiar projects. It cannot establish generalization to new repositories.

- Three reviewers rotated through the three path arms by task. Each
  received a question and the inspection of two endpoints after a path
  miss. They returned ordered file and line witnesses for the calls and
  a cited behavioral answer. Prior orientation and the failed path query
  are outside this measurement.
- **Full** used the current reply. **Both** kept both source windows,
  signatures and returned one-hop sites, dropping surrounding declaration
  lists and extra metadata. **Start** also dropped the destination source.
  Neither projection added weak hints. See [cycle 59](../navigation/FALLBACK59.md).
- Two different reviewers alternated ordinary orientation and an exact
  page on six other questions. Both received the same identifier and
  question and had to locate the declaration and answer a behavior
  question. The experimental page lists case-sensitive non-import matches
  by line and handle, with owner and file, within 3,200 characters.
- After each initial reply, reviewers could request up to six additional
  actions. They could inspect one handle with an optional line, orient on
  up to eight terms or read up to 60 lines of an indexed file. These were
  instructions to the reviewers. The CLI logs actions and the summary
  checks session length and ordering. Two attempts to pass a second
  handle and two oversized reads failed. All four replies count.

## Observations

Tokens count the actual reply strings with `o200k_base`, including the
initial question wrapper and errors. Requests, shell overhead, other
agent context and generated answers are excluded. The 98 logged replies
matched a fresh replay byte for byte.

| Arm | Initial | Follow-ups | Total | Calls incl. 6 initial | Inspect | Orient | Read | Errors included |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 10,762 | 13,976 | 24,738 | 25 | 9 | 1 | 9 | 1 |
| Both | 6,965 | 12,587 | 19,552 | 22 | 7 | 2 | 7 | 0 |
| Start | 5,746 | 13,792 | 19,538 | 24 | 9 | 1 | 8 | 2 |
| Normal orient | 4,583 | 4,201 | 8,784 | 14 | 2 | 0 | 6 | 1 |
| Exact name | 2,030 | 3,665 | 5,695 | 13 | 2 | 0 | 5 | 0 |

| Project | Full | Both | Start | Normal orient | Exact name |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dapper | 7,608 | 4,412 | 3,982 | 1,153 | 732 |
| Cobra | 4,748 | 3,376 | 3,060 | 724 | 490 |
| bytes | 2,085 | 2,173 | 3,077 | 942 | 1,234 |
| Scriban | 4,350 | 1,989 | 4,868 | 1,929 | 1,109 |
| chi | 2,679 | 2,501 | 1,252 | 1,532 | 701 |
| hashbrown | 3,268 | 5,101 | 3,299 | 2,504 | 1,429 |

Both saved 20.96% and Start saved 21.02%. Dapper alone contributed
3,196 of the 5,186 tokens saved by Both. On hashbrown the same projection
cost 1,833 extra. Exact name saved 35.17% overall and cost more on bytes.
The two question sets have different denominators. Do not combine the
savings or extrapolate to model billing.

## Evidence and answers

Compare the ordered call locations with compiler routes and lookup
locations with the frozen declarations. A sixth Terra reviewer scored
shuffled, manually transcribed short behavior answers against a key,
without arm or reviewer labels. The key was written after collection.
Each cell counts successes out of six.

| Arm | Exact locations | Correct behavior | Both checks |
| --- | ---: | ---: | ---: |
| Full | 5 | 5 | 4 |
| Both | 6 | 4 | 4 |
| Start | 6 | 6 | 6 |
| Normal orient | 6 | 5 | 5 |
| Exact name | 6 | 6 | 6 |

Full cited the closing brace at TemplateContext.cs line 1240 in Scriban.
The call was on line 1239. Full and Both missed the typed match in
Dapper's ConvertTo<T> before the null or DBNull branch, relevant when
the target accepts the value. Both described failure of ValidateFlagGroups
in Cobra instead of the preceding ValidateRequiredFlags. The judge
strictly required a pointer to ChainHandler in chi, costing normal
orientation one answer.

One observation per task and arm leaves reviewer differences and retries
confounded with format. The six successful Start answers warrant another
test. Claude Code was signed out, so the planned Sonnet 5 evaluation
did not run. Later trials use the [Codex runner](CODEX_AB.md). Keep both changes experimental.

## Reproduce the diagnostic

Use the [frozen inputs](../navigation/FALLBACK59.md) and their matching
read-only indexes under SYNAPSE_DATA_DIR. Map each project key in TASKS
to its absolute checkout path in roots.json. Preparation checks every
pair of handles against the original full reply. Use a fresh directory
for each trial. Keep checkout paths, source, answer keys and logs private.

```sh
python -m research.benchmarks.follow60 .ai/work prepare .ai/roots.json "$cs" "$go" "$rust"
python -m research.benchmarks.follow60 .ai/work x 1 show
```

Assign one session per reviewer, x/y/z for paths and p/q for lookups.
Repeat show once per task 1 through 6, allowing follow-ups with the same
prefix and one of `inspect HANDLE [LINE]`, `orient TERM ...` or
`read FILE FIRST COUNT` in place of show. Collect answers separately.

```sh
uv run --offline --frozen --extra dev --extra events --with tiktoken==0.14.0 python -m research.benchmarks.follow60 .ai/work summarize
```
