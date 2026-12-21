# Synapse optimization roadmap

Start with the [0.9.0 handoff](NEXT.md). Current baseline **v0.8.0** (`99a123c`).

**0.9 architecture decision.** [Existing language backends](../docs/architecture.md#semantic-backend-architecture)
own semantic resolution. Synapse owns the structural index, evidence
validation and agent navigation. Maintain 0.8.0 compatibility during
migration. New language work goes into adapters and regression tests.
Older proposals to expand in-house resolvers are superseded.

### Proposed 0.9.0 language scope

Prioritize Rust, Go, C#, TypeScript including TSX, and Python for
0.9.0. For each, check packaged setup, build selection, positive and
negative paths, edit recovery and structural fallback. Track mixed
roots and distribution separately. Keep the two consumer-facing MCP
tools and let the host select the adapter.

Assess Java and Kotlin on the JVM and Swift as optional additions.
Each needs evidence from its own toolchain and a realistic project.
Revisit their release placement after the core set is ready. Expand
language support incrementally in 0.9.x.

For TypeScript, the [Language Service comparison](navigation/NATIVE-0.9-52.md)
found a warm latency gain with explicit invalidation. The
[lifetime replay](navigation/NATIVE-0.9-53.md) preserved published
paths after idle eviction. [Selective discovery](navigation/NATIVE-0.9-54.md)
exposed reads of obsolete dependencies. Keep service reuse experimental
and limited to complete captures. Keep version-specific interfaces
inside the adapter. Evaluate [native TypeScript 7](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/)
separately because 7.0 shipped without the 6.x compiler API. Treat
[Angular template navigation](https://angular.dev/tools/language-service)
as a separate capability for inline and external templates. Check
the Angular language server against component and binding examples
before admitting framework-specific evidence.

#### TypeScript version comparison

Before adopting any TypeScript update, run the current pin and candidate
on the same host, sources and ordered edits. Use the [cycle 55 comparison](navigation/NATIVE-0.9-55.md#typescript-process-and-program-reuse)
for each version. Separate one-shot compilation, a persistent process
with a fresh program and service reuse. Record unsupported arms and
the adapter or transport used. A native interface needs its own control.
Never extrapolate the 6.0.3 speedup to a different compiler.

Check each candidate against its own fresh result and review changes
from the previous pin. Include files read, diagnostics, call coordinates,
exclusions and recovery across [dependency edits](navigation/NATIVE-0.9-52.md),
[worker failures](navigation/NATIVE-0.9-53.md) and [selective discovery](navigation/NATIVE-0.9-54.md).
Compare first path, warm source and verified path p50/p95, retained
heap and RSS. Keep the existing pin until discrepancies are explained.

### Release numbering and baselines

Number cycles within each release. The v0.8.0 release was cycle 80
of the previous series. **0.9 cycle 1** and **0.9 cycle 2** were originally
called 81 and 82. Keep those file names and commands for reproducibility.
The planned 83 becomes **0.9 cycle 3**. Historical references retain
their original numbers.

Original baseline **v0.7.0** (`36e710a`), recorded 2026-12-12. This is a research backlog.
Track engine speed, context cost, navigation quality and API adoption
separately. Use the [0.9 research sequence](#09-research-sequence) for
current priorities.

See [token savings by release and experiment](TOKEN_SAVINGS.md). Update that
summary when a trial changes the evidence or a candidate ships. Record the
baseline, workload, token scope, quality checks and decision.

## Active backlog · Agent navigation and engine performance

Keep the eight existing directions alongside the new ninth track.
The A, B and C assignments from cycle 36 are historical. Experiments need evidence before changing the default tools.

| ID | Priority | Direction | Experiment and acceptance checks |
| --- | --- | --- | --- |
| 1 · A | P0 | Warm SQLite reads | Avoid repeated schema setup, combine readiness probes and evaluate connection reuse. Compare connections, SQL counts and p50/p95 for orient and inspect. Require identical replies, safe upgrades, stale-writer rejection and detection of replaced databases. |
| 2 · B | P0 | Fresh results after edits | Trigger reconciliation from file events or verified stale source. Batch bursts. Target 100–300 ms from edit to correct navigation. Compare idle CPU and check overflow, lost notifications, nested directories, renames, ignore rules and periodic recovery against clean builds. |
| 3 · C | P0 | Git diff to symbols | Map both sides of hunks to declarations, including deletion, rename, signature and body changes. Cover staged, unstaged and untracked files. Report missing evidence and measure calls, tokens and accuracy on review tasks. |
| 4 · C | P1 | Related tests | Walk incoming proven calls from changed symbols. Rank tests by distance, confidence and independent paths. Show file and line witnesses, bound traversal and flag gaps. Check recall on known tests and false positives on unrelated tests. |
| 5 | P1 | Cross-call context deduplication | Replay complete agent trajectories. Compare explicit known projections with full replies, including selector and retry costs. Invalidate changed projections and recover safely after context loss. |
| 6 | P0 | Semantic backend migration | Integrate Rust batch evidence and Roslyn point queries. Use Go package targets, C# interfaces and DI, TypeScript barrels and inheritance, Python imports and methods, C headers and conditional code as acceptance cases for existing analyzers. Preserve structural fallback and measure precision and recall. |
| 7 | P1 | Adaptive watcher scheduling | Compare per-root activity, backoff and fair scheduling under a shared CPU and memory budget. Measure idle CPU, peak USS, small wake p95 and longest wait during sustained large edits. |
| 8 | P2 | Git-assisted branch reconciliation | Use tree differences plus staged, unstaged and untracked files to narrow scans. Test ignored files, submodules, conflicts, rebase and divergence from disk. Fall back to a complete crawl and compare graphs to clean builds. |
| 9 | Research | Agent Guidance & API Adoption | Test whether agents choose existing navigation modes appropriately. Compare total task cost, evidence and recovery, including instruction delivery and upgrade safety. |

Track correctness, unsupported claims, time to first useful evidence, total
input tokens, calls and manual reads on the same tasks across all tracks.
Keep structural evidence distinct from model interpretation.

## Agent Guidance & API Adoption

The 0.9 hypothesis is that some existing API capabilities go unused
because clients deliver incomplete, duplicated or poorly placed guidance.
Test short navigation advice, conditional hints, distribution across six
instruction layers and safe upgrades of managed content. Keep the two
default tools and leave planning and interpretation to the agent.
A 5–15% reduction in total interaction cost against v0.8.0 is a target
to test, conditional on preserving correctness and evidence accuracy.

The [delivery audit and experiment plan](AGENT_GUIDANCE.md) records
the six surfaces, file ownership risks, proposed variants A–F, metrics
and acceptance checks. [0.8 cycle 74](benchmarks/TRIAL74.md#voluntary-compact-inspection)
found 0/16 → 8/16 voluntary compact uses after a wording change, with
16/16 correct per arm and 3.07% less visible exchange. [0.8 cycle 77](benchmarks/TRIAL77.md#agent-results)
found different adoption by model. Both gains predate the baseline.
[Free starts](benchmarks/TRIAL79.md) and [unsuccessful guidance](benchmarks/TRIAL76.md)
make held-out behavior and full setup cost essential.

## 0.9 research sequence

Cycle 10 starts implementation. Keep guidance experiments independent
of backend changes. Change one variable per comparison.

| Cycle or queue | Question and connection to existing work |
| --- | --- |
| 4 · Delivery and ownership | [Measured](GUIDANCE-0.9-04.md) on historical adapter files, Codex prompt input and a fresh MCP connection. Live client caching remains open. |
| 5 · Mode choice | [Fixed paired A/C results](benchmarks/GUIDANCE05.md) for line windows, sequential reading and already-visible evidence. |
| 6 · Engine and watcher | [Measured](engine/PROFILE-0.9-06.md) on tracks 1, 2 and 7. Keep grouped counts and polling unchanged. |
| 7 · Placement | [A/B stopping rule](benchmarks/GUIDANCE07.md) helped on supplied evidence. No consistent free-start win. |
| 8 · Compact constraints | [A/C comparison](benchmarks/GUIDANCE08.md) preserved useful batches. Keep the existing description. |
| 9 · Native semantic backends | [Rust paths and Roslyn point queries](navigation/NATIVE-0.9-09.md) improved reach but exposed inactive calls. Keep offline. |
| 10 · First backend integration | [Shared contract, Rust import and Roslyn control](navigation/NATIVE-0.9-10.md). Inspection opens local targets. Build activity remains unverified. |
| 11 · Refresh after edits | [Background publication and edit replay](navigation/NATIVE-0.9-11.md). The explicit host preserves structural access while the backend refreshes. |
| 12 · Active Rust calls | [Build-specific evidence](navigation/NATIVE-0.9-12.md) matched both endpoints of 11 active calls and excluded six inactive uses in selected controls. |
| 13 · Rust path replay | [Isolated replay](navigation/NATIVE-0.9-13.md) verified 88 known positive routes on two Rust crates, including the three earlier failures. |
| 14 · Internal path inspection | [Live path replay](navigation/NATIVE-0.9-14.md) reproduced the 88 original routes and both transitions. A changed generation discards the full answer. |
| 15 · Explicit Rust producer | [Packaged producer](navigation/NATIVE-0.9-15.md) selected indexed Rust sites and preserved all 88 original routes in a wheel replay. |
| 16 · Rust refresh | [Ordinary saves](navigation/NATIVE-0.9-16.md) recovered with one export when the structural writer finished late. All eight fixed replay files matched cycle 15. |
| 17 · Direct Roslyn point queries | [C# point queries](navigation/NATIVE-0.9-17.md) refreshed the selected declaration after a factory edit and excluded candidates from paths. |
| 18 · Roslyn project context | [Project references and build selection](navigation/NATIVE-0.9-18.md) matched the SDK compiler after an edit and configuration switch. |
| 19 · Go package evidence | [Two-package replay](navigation/NATIVE-0.9-19.md) verified six static calls, kept interface dispatch separate and followed the selected build tag. |
| 20 · Go dependency coverage | [Offline imports and replacements](navigation/NATIVE-0.9-20.md) retained local calls and withheld external targets. |
| 21 · Go path replay | [Fixed compiler labels](navigation/NATIVE-0.9-21.md) verified 773 structural routes and 1,122 provider routes. Both arms rejected 31 controls. |
| 22 · Roslyn project inputs | [Local MSBuild imports](navigation/NATIVE-0.9-22.md) withdrew stale declarations after an edit, deletion and a late reply. |
| 23 · Rust workspace features | [Cross-crate feature selection](navigation/NATIVE-0.9-23.md) matched both compiled paths and withheld a graph for an invalid feature. |
| 24 · Explicit backend paths through MCP | [In-memory MCP clients](navigation/NATIVE-0.9-24.md) verified Rust and Go paths with unchanged tool schemas. |
| 25 · Backend paths over stdio | [Independent stdio clients](navigation/NATIVE-0.9-25.md) verified Go recovery, Rust shutdown and shared watcher survival. |
| 26 · Trusted Go modules | [Installed server](navigation/NATIVE-0.9-26.md) verified cold navigation, module changes and recovery without a backend switch. |
| 27 · Trusted Rust workspaces | [Installed Cargo replay](navigation/NATIVE-0.9-27.md) verified real and cross-crate paths, failure recovery and cancellation. |
| 28 · Roslyn call evidence | [Project invocation replay](navigation/NATIVE-0.9-28.md) verified callers and overloads across projects without guessing interface dispatch. |
| 29 · Trusted C# projects | [Installed SDK replay](navigation/NATIVE-0.9-29.md) verified a Serilog path, automatic project refresh and recovery without a restore. |
| 30 · TypeScript call evidence | [Compiler replay](navigation/NATIVE-0.9-30.md) verified overload implementations and path changes after re-export, inherited config and package edits. |
| 31 · Trusted TypeScript projects | [Installed TypeScript replay](navigation/NATIVE-0.9-31.md) checked a real call chain, 12 fixture generations and cancellation. |
| 32 · Python call evidence | [Pyright replay](navigation/NATIVE-0.9-32.md) verified local implementations, re-exports, search paths and stub changes. |
| 33 · Trusted Python projects | [Installed Python replay](navigation/NATIVE-0.9-33.md) verified idna from an empty index, eight generations and worker cancellation. |
| 34 · Coverage across five languages | [Fixed replay](navigation/NATIVE-0.9-34.md) verified 126/136 direct pairs on prepared roots. Only two original roots selected an analyzer. |
| 35 · Python method callers | [Installed method replay](navigation/NATIVE-0.9-35.md) recovered the four Python calls and retained all ten exclusions across five languages. |
| 36 · C# constructor calls | [Installed Roslyn replay](navigation/NATIVE-0.9-36.md) verified the Serilog constructor and retained all 75 structural positives. |
| 37 · TypeScript member calls | [Execution controls](navigation/NATIVE-0.9-37.md) changed all six runtime targets without changing the compiler selections. Keep the five pairs excluded. |
| 38 · TypeScript dependency layouts | [Installed dependency replay](navigation/NATIVE-0.9-38.md) verified bounded declaration inputs and withdrawal through eleven generations. |
| 39 · Compiler inputs for larger TypeScript projects | [Compiler replay](navigation/NATIVE-0.9-39.md) reproduced eleven states with a smaller capture and isolated a missing eligibility check. |
| 40 · Bounded TypeScript project membership | [Background discovery](navigation/NATIVE-0.9-40.md) caught nested projects and recovered seven generations without filesystem events. |
| 41 · TypeScript discovery without fixture assumptions | [Compiler-selected reads](navigation/NATIVE-0.9-41.md) matched eleven offline compiler states and verified an independent bundler project. |
| 42 · Installed TypeScript discovery trial | [Installed stdio replay](navigation/NATIVE-0.9-42.md) verified six generations above 8 MiB, recovery and worker shutdown. |
| 43 · Rust call sites in matchit | [Offline standard library metadata](navigation/NATIVE-0.9-43.md) recovered six sites, reaching 82/82 with the same 46 pairs. |
| 44 · Rust toolchain coverage | [Offline host checks](navigation/NATIVE-0.9-44.md) distinguished missing sources from incomplete metadata. Both crates recovered in fresh sessions. |
| 45 · Rust trait evidence | [Trait declarations](navigation/NATIVE-0.9-45.md) distinguished 206 declarations, 53 implementation candidates and 17 disagreements in memchr. |
| 46 · C# conditional signatures | [Shared block coordinates](navigation/NATIVE-0.9-46.md) recovered all 13 Serilog sites under FEATURE_SPAN. |
| 47 · C# target framework selection | [Two builds](navigation/NATIVE-0.9-47.md) selected different overloads with identical restore metadata. Keep one verified target. |
| 48 · Python environment selection | [Two host environments](navigation/NATIVE-0.9-48.md) exposed stale external re-exports and a stub that changed a local call target. |
| 49 · Python import evidence | [Pyright import checks](navigation/NATIVE-0.9-49.md) withheld external re-exports and retained the independent local path. |
| 50 · Python package evidence | [Two relative imports](navigation/NATIVE-0.9-50.md) shared Pyright evidence under a stub but called different functions. Keep both idna sites unverified. |
| 51 · TSX call evidence | [Verified mixed TS/TSX paths](navigation/NATIVE-0.9-51.md) through edits and recovery. The Language Service also resolved two non-call uses. |
| 52 · TypeScript Language Service | [Matched 51/51 snapshots](navigation/NATIVE-0.9-52.md) with explicit resolution invalidation. Versions alone missed three dependency changes per trial. |
| 53 · TypeScript worker lifetime | [Persistent worker replay](navigation/NATIVE-0.9-53.md) matched 51/51 results, rejected late replies and retained the published path after eviction. |
| 54 · TypeScript compiler-selected inputs | [Retained programs read obsolete declarations](navigation/NATIVE-0.9-54.md) even when the new graph was correct. Keep fresh discovery. |
| 55 · Installed backend readiness | [One wheel matched 158/158 rows](navigation/NATIVE-0.9-55.md). Service reuse cut warm TSX latency by 26% against a resident compiler. |
| 56 · Host provisioning | [Tested 20 installed sessions](navigation/NATIVE-0.9-56.md) across the five families. Reuse SDKs and supply missing components per family. |
| 57 · Host tool discovery | [Matched all 64 case scores](navigation/NATIVE-0.9-57.md) with external Rust and TypeScript tools in approved locations. |
| 58 · Tool replacement during a session | [One Rust generation used two executable identities](navigation/NATIVE-0.9-58.md). Keep active tool directories stable. |
| 59 · Tool identity at launch | [Both replacements ran after the final check](navigation/NATIVE-0.9-59.md). The research monitor withheld both paths. Keep active tool sets stable. |
| 60 · Versioned tool activation | [Verified 10/10 paths after edits](navigation/NATIVE-0.9-60.md) across concurrent sessions during activation and rollback. |
| 61 · Independent tool activation | [Switched Rust and TypeScript independently](navigation/NATIVE-0.9-61.md) with the fixed layout still available. |
| 62 · Installed family selection | [Verified independent selection in the wheel](navigation/NATIVE-0.9-62.md) and matched 158/158 fixed-layout rows. |
| 63 · Remaining tool families | [Verified 12/12 paths after edits](navigation/NATIVE-0.9-63.md) in read-only Go, Roslyn and Pyright directories. Check the Roslyn build host separately. |
| 64 · Installed selection for all five families | [Verified independent selection for all five families](navigation/NATIVE-0.9-64.md) with the installed wheel. |
| 65 · Mixed workspace boundaries | [Replayed twelve sessions](navigation/NATIVE-0.9-65.md) and found indistinguishable misses across a nested Go module boundary. |
| 66 · Go build membership | [Identified seven excluded requests](navigation/NATIVE-0.9-66.md) with the helper's selected files and preserved all 50 UUID outcomes. |
| 67 · Go path coverage and retries | [Verified the Go check in the development wheel](navigation/NATIVE-0.9-67.md). Stable exclusions stopped the bounded client after one request. |
| 68 · C# build membership | [Verified Roslyn document selection](navigation/NATIVE-0.9-68.md) across a project reference and Compile item changes. |
| 69 · TypeScript and TSX program membership | [Matched the compiler program](navigation/NATIVE-0.9-69.md) across ordinary capture and selective discovery, including TSX imports. |
| 70 · Rust build membership | [Found a compiled file absent from SCIP](navigation/NATIVE-0.9-70.md). Keep Rust membership unknown. |
| 71 · Python analysis scope | [Verified calls in both copies of a module](navigation/NATIVE-0.9-71.md) as the import switched between them. |
| 72 · Python diagnostic isolation | [Rejected filtering by binding chain](navigation/NATIVE-0.9-72.md) after two target mismatches and one failed import. |
| 73 · Python re-export reassignment | [Withheld a reassigned alias](navigation/NATIVE-0.9-73.md) while preserving calls through other bindings. |
| 74 · Five-family regression check | [Matched all 146 cases](navigation/NATIVE-0.9-74.md) and verified source visibility during blocked refresh in all five families. |
| 75 · Inherited C# build inputs | [Withdrew stale overloads](navigation/NATIVE-0.9-75.md) when MSBuild settings sit above the trusted project. |
| 76 · Nested C# entry project | [Verified shared settings and sibling isolation](navigation/NATIVE-0.9-76.md) with an explicit project in a disposable install. |
| 77 · Nested C# project references | [Verified twelve generations](navigation/NATIVE-0.9-77.md) across a real project reference, optional imports and restore failures. |
| 78 · Conditional C# build inputs | [Corrected stale overloads](navigation/NATIVE-0.9-78.md) after local flag creation and removal. |
| 79 · C# refresh during builds | [Observed recovery after output bursts](navigation/NATIVE-0.9-79.md) and verified build conditions in both bin and obj. |
| 80 · C# refresh coalescing | [Reduced repeated Roslyn launches](navigation/NATIVE-0.9-80.md) with a bounded delay after cancellation in disposable installs. |
| 81 · C# refresh on Serilog | [Verified recovery after overlapping saves](navigation/NATIVE-0.9-81.md) and retained immediate retries. |
| 82 · Installation and upgrade baseline | [Verified local replacement of v0.8.0](navigation/NATIVE-0.9-82.md) and found identical diagnostics with and without verified paths. |
| 83 · Navigation diagnostics | [Distinguished structural and verified path support](navigation/NATIVE-0.9-83.md) in the existing doctor check. |
| 84 · Offline Go helper installation | [Verified recovery after interrupted updates](navigation/NATIVE-0.9-84.md) and found an SDK lookup failure in trimmed binaries. |
| 85 · Go SDK selection for portable helpers | [Verified edits across three launches](navigation/NATIVE-0.9-85.md) with a host SDK recorded per helper. |
| 86 · Third Go helper update | [Verified three live installations](navigation/NATIVE-0.9-86.md) through edits, interrupted updates and rollback. |
| 87 · Go upgrade compatibility | [Compared both upgrade orders](navigation/NATIVE-0.9-87.md) and verified the older server with a process-local SDK. |
| 88 · Offline Rust upgrades | [Verified Rust installation and rollback](navigation/NATIVE-0.9-88.md) with a 372-file inventory and a cross-crate call. |
| 89 · Offline Node tool upgrades | [Verified independent TypeScript and Pyright updates](navigation/NATIVE-0.9-89.md) on one Node host. |
| 90 · Offline Roslyn upgrades | [Verified Roslyn updates and project writes](navigation/NATIVE-0.9-90.md) and summarized five-family rollout decisions. |
| 91 · Offline delivery rehearsal | [Verified five families outside the checkout](navigation/NATIVE-0.9-91.md) with local wheels, grammars and host tools. |
| 92 · Managed Go SDK selection | [Verified portable Go helpers with an optional host SDK record](navigation/NATIVE-0.9-92.md) and preserved existing layouts. |
| 93 · Offline grammar requirements | [Compared four caches](navigation/NATIVE-0.9-93.md) and retained full offline setup after a missing parser blocked the workspace. |
| 94 · Mixed repository coverage | [Compared 895 files across three repositories](navigation/NATIVE-0.9-94.md) and verified Go recovery under a nested grant. |
| 95 · Linked sources in Roslyn | [Compared two successful builds](navigation/NATIVE-0.9-95.md). One external document blocked verification for the whole project. |
| 96 · Capability and readiness | [Clarified what doctor checks](navigation/NATIVE-0.9-96.md) without extra project evaluation. |
| 97 · Five families before release | [Reproduced all 146 outcomes](navigation/NATIVE-0.9-97.md) and verified edit recovery across five families. |
| 98 · Go delivery from release artifacts | [Rebuilt the approved helper](navigation/NATIVE-0.9-98.md) from six local dependency files and verified both delivery paths. |
| 99 · Offline Roslyn delivery | [Compared complete Roslyn output with a clean offline build](navigation/NATIVE-0.9-99.md) and isolated 18 helper dependencies. |
| 100 · Offline TypeScript and Python delivery | [Verified independent npm archives](navigation/NATIVE-0.9-100.md) on one Node runtime in both orders. |
| 101 · Offline Rust delivery | [Verified the analyzer and decoder together](navigation/NATIVE-0.9-101.md) and isolated a missing locked crate. |
| 102 · Release readiness | [Verified the fresh default installation](navigation/NATIVE-0.9-102.md) and found a doctor scope discrepancy. |
| 103 · Doctor instruction scope | [Fixed global and project instruction checks](navigation/NATIVE-0.9-103.md) and verified the installed CLI. |
| 104 · Local release rehearsal | [Built and upgraded to 0.9.0 locally](navigation/NATIVE-0.9-104.md) and reproduced a project setup conflict. |
| 105 · Project setup after upgrade | [Preserved a working pinned command](navigation/NATIVE-0.9-105.md) and aligned preview with installation. |
| 106 · Release candidate and plugins | [Installed one shared bundle](navigation/NATIVE-0.9-106.md) through Codex and Claude Code and verified the release file set. |
| 107 · Plugin bootstrap and upgrades | [Verified first launch, offline reuse and Git updates](navigation/NATIVE-0.9-107.md) for both plugin clients. |
| 108 · Plugin workspace selection | [Verified Codex project isolation](navigation/NATIVE-0.9-108.md) and enabled explicitly trusted paths from the plugin cache. |
| 109 · Plugin release checks | [Verified project selection and runtime upgrades](navigation/NATIVE-0.9-109.md) on macOS. A cold request can precede tool discovery. |
| 110 · Plugin startup and platforms | [Verified same-thread recovery and independent Rust libraries](navigation/NATIVE-0.9-110.md). Added platform checks to CI. |
| 111 · Plugin release readiness | [Checked native client discovery and model arguments](navigation/NATIVE-0.9-111.md). Added both clients to platform CI. |
| 112 · Candidate inventory | [Verified the release inputs](navigation/NATIVE-0.9-112.md) in a disposable copy. Native CI remains pending. |
| 113 · Handle and file selection | [Compared a short file-selection reminder](navigation/NATIVE-0.9-113.md). Keep current descriptions. |
| 114 · Go path recovery | [Recovered ten generic Go routes](navigation/NATIVE-0.9-114.md) and checked free starts. |
| 115 · Go helper delivery | [Verified the updated helper and wheel](navigation/NATIVE-0.9-115.md) with two offline installations. |
| 116 · Go index upgrade | [Fixed stale shared writers](navigation/NATIVE-0.9-116.md) that lost Go sites on the first edit. |
| 117 · SQLite readers during repair | [Recovered transient readers](navigation/NATIVE-0.9-117.md) and removed a two-minute wait after failed publication. |
| 118 · Multi-project upgrade | [Verified recovery with two projects](navigation/NATIVE-0.9-118.md) and identified the remaining public release gates. |
| 119 · Release integration | [Integrated main and pinned the rebuilt wheel](navigation/NATIVE-0.9-119.md). Fixed guide links on the website. |
| 120 · Release pull request | [Verified native plugin discovery on Ubuntu and Windows](navigation/NATIVE-0.9-120.md) in PR #76. |
| 121 · Release documentation | [Updated Quick start, trusted project guides and release notes](navigation/NATIVE-0.9-121.md). |
| 122 · Public release | [Review, merge and validate the public artifacts](NEXT.md#09-cycle-122--public-release). |
| 0.9.x · More plugin clients | Assess OpenCode first, then other clients with native plugin delivery. Keep existing CLI adapters available. |
| Following · Semantic backends | [Review coverage and rollout](NEXT.md#following--other-languages) before retiring legacy rules. |
| Queued · Graph and recovery | [Keep Go recovery checks](NEXT.md#queued--why-paths-fail-in-go) separate from task-level cost claims. Keep F for verified duplication and validate stopping separately on held-out contexts. |
| Next · Recovery | Track 6 separates missing graph edges from navigation mistakes. Test D only where observed failures remain after wording changes. Test E against the strongest single change and A on held-out tasks. |
| Continuing work | Tracks 3–4 retain offline Git review, writer isolation, Windows cleanup and test recall. Track 8 keeps branch reconciliation and dirty-worktree parity. The pinned 50–100 task evaluation suite, cold indexing and cross-turn context work continue separately. |

## 0.9 cycle 121 · Release documentation

[Both site builds](navigation/NATIVE-0.9-121.md) passed before and after
a simulated release. The public catalog commands appear in Quick Install
once stable 0.9.0 is listed. Selecting a plugin hides direct registration.

## 0.9 cycle 120 · Release pull request

[PR #76](navigation/NATIVE-0.9-120.md) exercises the installed wheel and
both plugin clients on hosted runners. The launcher check keeps stdin
open until the MCP response arrives. Windows tests verify explicit
source rejection while retaining path evidence.

## 0.9 cycle 119 · Release integration

[The local candidate](navigation/NATIVE-0.9-119.md) combines the CLI,
website and plugin changes. Both native clients loaded both tools on
macOS. The two-project upgrade still requires stopping old sessions.
Check the reviewed commit on Ubuntu and Windows before tagging.

## 0.9 cycle 118 · Multi-project upgrade

[Both upgrade arms](navigation/NATIVE-0.9-118.md) required stopping
the old shared sessions. After restart the new server reused handles,
saw edits in both projects and rejected older clients. The upgrade
guide now covers this case. [Release readiness](navigation/NATIVE-0.9-118.md#public-release-decision)
depends on integration with main and verification of the final revision.

## 0.9 cycle 117 · SQLite readers during repair

[Five installed checks](navigation/NATIVE-0.9-117.md) separated an
open SQLite reader from a competing rebuild. A persistent reader
returned an error in 5.381 seconds, down from 121.585. Both callers
recovered on the original request when the reader closed during
publication. Keep the progress deadline for active writers.

## 0.9 cycle 116 · Go index upgrade

[An installed upgrade](navigation/NATIVE-0.9-116.md) returned a
correct path, then lost it after an edit. Shared registration now
checks the reference fingerprint. Writer 44 refreshes older indexes,
including those with stale relations under a current fingerprint.
A diagnostic reader exposed a separate 120-second wait during repair.

## 0.9 cycle 115 · Go helper delivery

[The installed check](navigation/NATIVE-0.9-115.md) found a missing
index site for a parenthesized Go call. Neutral reference captures
now let the compiler bind it. A binary rebuilt from the distribution
matched the prebuilt helper. The updated wheel pin ships in the
0.9.4 plugin manifests.

## 0.9 cycle 114 · Go path recovery

[The held-out replay](navigation/NATIVE-0.9-114.md) verified 173/173
positive pairs after a Go adapter fix. Both runs rejected 32/32
negative controls. Free starts distinguished an excluded endpoint
from an in-build miss. Keep the current guidance.

## 0.9 cycle 113 · Handle and file selection

[The paired experiment](navigation/NATIVE-0.9-113.md) separated
file selection from parameter validity and answer attribution.
On Sol the reminder saved one call. Its 30 tokens per delivery
outweighed the savings. Keep explicit scope and both current tools.

## 0.9 cycle 112 · Candidate inventory

[The complete candidate](navigation/NATIVE-0.9-112.md) passed the local
packaging checks after a mirrored skill formatting change and an updated
wheel pin. Both catalogs installed plugin 0.9.3. Require results from
the actual revision on Ubuntu and Windows before tagging.

## 0.9 cycle 111 · Plugin release readiness

[The client checks](navigation/NATIVE-0.9-111.md) now exercise both
marketplace installations and require live tool inventories. Windows
and Ubuntu results remain pending. A local model improved first-handle
selection with a short reminder but still made nine parameter errors
across four tasks. Follow up on same-name symbols and file attribution
without changing the default instructions from this sample.

## 0.9 cycle 110 · Plugin startup and platforms

[Codex readiness checks](navigation/NATIVE-0.9-110.md) showed that
an immediate cold turn missed the tools in all three trials. The next
turn after readiness saw them in all three. Keep startup optional.
A local model copied the current directory even inside a worktree
subdirectory. Preserve the explicit scope and test argument selection
separately. Rust slot switching passed with a private driver per slot.

## 0.9 cycle 109 · Plugin release checks

[Installed client checks](navigation/NATIVE-0.9-109.md) confirmed
automatic project selection in Claude Code. Codex received the path
instruction when the tools were available. All three cold first requests
lacked the tools. Measure readiness and voluntary path selection separately.
The direct OpenCode adapter connected after startup.

## 0.9 cycle 108 · Plugin workspace selection

The [Codex thread experiment](navigation/NATIVE-0.9-108.md) compared a
direct server with the installed plugin. Codex supplied the session
directory only to the direct connection. Keep explicit `workspace_path`
on plugin calls. Only an exact match to the host grant can activate the
monitor. Exercise the remaining platform and client cases next.

## 0.9 cycle 107 · Plugin bootstrap and upgrades

Adopt the Synod first-launch model. The [shared launcher](navigation/NATIVE-0.9-107.md)
uses uv to install the pinned engine and initialize missing parsers.
Keep downloads outside indexing and preserve independent CLI setups.
A Codex server launched in its plugin cache requires explicit absolute
roots. Cycle 108 verified project selection and trusted paths.

## 0.9 cycle 106 · Release candidate and plugins

Include Codex and Claude Code plugin installation in 0.9.0. The
[shared package](navigation/NATIVE-0.9-106.md) registers the local
server and delivers the same skill as the CLI. Cycle 107 superseded the manual
runtime and grammar setup. A plugin needs no edits to an agent's
instructions and no shell hooks.
For 0.9.x, evaluate OpenCode's native installation and lifecycle
separately before extending the integration to other clients.

## 0.9 cycle 105 · Project setup after upgrade

The [repeated upgrade](navigation/NATIVE-0.9-105.md) preserved all nine
agent files. Setup checks MCP conflicts before downloads and indexing.
Only equivalent sibling Python aliases in a managed virtual environment
command qualify. The saved project command still served both tools.
Cycle 106 reviewed the release files and upgrade instructions.

## 0.9 cycle 104 · Local release rehearsal

The [local release comparison](navigation/NATIVE-0.9-104.md) kept
the same navigation results and agent files across a real version
upgrade. Project setup rejected an interpreter alias despite a
working pinned command. Cycle 105 checked both the preview and installer.

## 0.9 cycle 103 · Doctor instruction scope

The [installed CLI comparison](navigation/NATIVE-0.9-103.md)
confirmed that explicit user scope checks global guidance. Project
setup respects its own path and instruction opt-out. Rehearse the
versioned build and upgrade in a disposable copy next.

## 0.9 cycle 102 · Release readiness

The [fresh installation](navigation/NATIVE-0.9-102.md) served six
source types without optional tools. Keep structural navigation as
the default and verified paths experimental. Doctor still checked
project instructions with user scope. Fix that diagnostic next.

## 0.9 cycle 101 · Offline Rust delivery

The [installed Rust replay](navigation/NATIVE-0.9-101.md) preserved
the active bundle after six incomplete updates. Both projects
verified local calls. After restoring a missing crate, restart the
server to verify unchanged source. Review all five families against
a fresh build next.

## 0.9 cycle 100 · Offline TypeScript and Python delivery

The [installed Node replay](navigation/NATIVE-0.9-100.md) verified
all eight edits and preserved both selections after four incomplete
updates. Keep the two full archives independent. Reduced layouts
saved 32.3% of staged bytes on small fixtures. Check Rust next.

## 0.9 cycle 99 · Offline Roslyn delivery

The [installed Roslyn replay](navigation/NATIVE-0.9-99.md) verified
both delivery paths and retained v1 after a broken MSBuild host.
Prefer the complete approved output on a matching SDK. Project
restore remains explicit. Check TypeScript and Pyright next.

## 0.9 cycle 98 · Go delivery from release artifacts

The [Go delivery replay](navigation/NATIVE-0.9-98.md) isolated
three build dependencies from project requirements. Prefer an
approved executable plus a host-local SDK record when available.
The offline source build produced the same bytes. Keep staging
outside navigation and test the C# delivery path next.

## 0.9 cycle 97 · Five families before release

The [installed comparison](navigation/NATIVE-0.9-97.md) matched
cycle 74 with fixed tools and independent selections. All 75
structural hits survived and verification added 56. The five
TypeScript member misses remain deliberately withheld. Test Go
delivery from release artifacts before expanding language scope.

## 0.9 cycle 96 · Capability and readiness

The [installed comparison](navigation/NATIVE-0.9-96.md) confirmed
that a healthy capability check covers both successful and unavailable
paths. Doctor now says that it tested no path when the fresh server
advertises verification. MCP instructions, grants and calls stayed
unchanged. Clean and upgraded Go installations also passed.

## 0.9 cycle 95 · Linked sources in Roslyn

The [installed replay](navigation/NATIVE-0.9-95.md) withdrew both
verified calls when a project switched to a linked file outside its
root. Restoring local inclusion recovered both in a new generation.
Keep the grant unchanged. A successful doctor check establishes
capability even when no verified generation is available.

## 0.9 cycle 94 · Mixed repository coverage

The [pinned snapshots](navigation/NATIVE-0.9-94.md) each needed a
different auxiliary parser. Eight binaries plus the C# wheel matched
the complete cache on file coverage and selected structural evidence.
A real nested Go module rejected an invalid build and verified the
repair with a new generation. Keep full setup and scoped grants.

## 0.9 cycle 93 · Offline grammar requirements

The [installed replay](navigation/NATIVE-0.9-93.md) compared empty,
TypeScript-only, priority and complete pack caches. Five binaries
plus the C# wheel matched all six handle pairs and path outcomes
on the small mixed project. Only the complete cache passed offline
installation and kept navigation available when Java appeared.
Keep full provisioning and explicit installation for 0.9.0.

## 0.9 cycle 92 · Managed Go SDK selection

The [two installed wheels](navigation/NATIVE-0.9-92.md) exercised
12 trusted launches and 12 untrusted controls. The new server
verified portable Go calls through edits, restart and reactivation
with a host SDK record. Rejected records stayed structural even with
a working ambient SDK. Older servers still ignore the record.

## 0.9 cycle 91 · Offline delivery rehearsal

Two [sandboxed installations](navigation/NATIVE-0.9-91.md) exercised
42 MCP sessions and 42 doctor checks on macOS arm64. Offline Codex
setup required the grammar cache. The two tools served all five
families before provisioning. Trusted calls worked in all five with
host prerequisites. Preserve the structural default and resolve the
portable Go helper's SDK at launch.

## 0.9 cycle 90 · Offline Roslyn upgrades

The [installed replay](navigation/NATIVE-0.9-90.md) rejected an
incomplete MSBuild host and preserved the previous selection through
interrupted activation. All five post-edit checks passed. Design-time
output stayed under obj and the restore files retained their contents.
Use the [five-family summary](navigation/NATIVE-0.9-90.md#rollout-decisions-for-090)
to separate delivery requirements from host prerequisites.

## 0.9 cycle 89 · Offline Node tool upgrades

The [shared Node replay](navigation/NATIVE-0.9-89.md) rejected two
partial packages and interrupted each activation in turn. New sessions
kept using the unaffected package. All 15 trusted checks after saves
verified current source and new generations through rollback. Carry
the same checks to Roslyn with its MSBuild host.

## 0.9 cycle 88 · Offline Rust upgrades

The [installed Rust replay](navigation/NATIVE-0.9-88.md) rejected an
incomplete decoder and a modified analyzer before launch. Both
interrupted updates preserved v1. Open sessions kept their original
analyzer and decoder through edits and rollback. Validate whole
directories and a fixture call before activation. Test the two Node
packages independently next.

## 0.9 cycle 87 · Go upgrade compatibility

The [mixed installation replay](navigation/NATIVE-0.9-87.md) found
two independent problems. A candidate starting on managed v1 without
an SDK record stayed structural. A current server starting on portable
v2 advertised verified paths but needed GOROOT at launch. All four
scoped controls recovered. Keep v3 for upgraded readers and test
multi-file Rust installation next.

## 0.9 cycle 86 · Third Go helper update

The [third installation](navigation/NATIVE-0.9-86.md) preserved both
older sessions and their SDK bindings. Two publication interruptions
kept v2 active. A fresh cycle 85 server on v3 retained only structural
navigation. Check upgrade order before rollout and keep inactive
directories while readers can still launch helpers.

## 0.9 cycle 85 · Go SDK selection for portable helpers

The [installed replay](navigation/NATIVE-0.9-85.md) reproduced package
failures after successful installation. Binding the host SDK to the
trimmed helper restored verified paths and edits with unset, correct
and stale GOROOT. Five invalid or absent records retained structural
navigation. Keep the binding experimental until older installations
can migrate safely.

## 0.9 cycle 84 · Offline Go helper installation

The [staging experiment](navigation/NATIVE-0.9-84.md) kept the original
selection on failure and reused a validated directory after interruption.
Open servers retained their own executables through rollback. Both slots
can be occupied. Keep updates outside navigation and test the Go SDK
location at runtime before shipping a portable helper.

## 0.9 cycle 83 · Navigation diagnostics

The [Codex and Go replay](navigation/NATIVE-0.9-83.md) confirmed that
doctor can report verified path support from the existing handshake.
Structural navigation remains healthy without a grant or helper.
Next check offline helper installation and replacement on the host.

## 0.9 cycle 82 · Installation and upgrade baseline

The [offline replay](navigation/NATIVE-0.9-82.md) retained the Go
index and user changes in Codex. Repeating setup refreshed recognized
older guidance and rejected modified content. Trust and installed
helpers remained independent. Report navigation capabilities in doctor
before expanding provisioning. Keep the two public tools unchanged.

## 0.9 cycle 81 · C# refresh on Serilog

The [installed comparison](navigation/NATIVE-0.9-81.md) switched a
real call between three methods under independent offline builds.
Both policies withdrew superseded paths. Two quick saves cost the
same number of launches with either policy. Keep coalescing experimental
and check setup, upgrade and fallback before further tuning.

## 0.9 cycle 80 · C# refresh coalescing

The [paired replay](navigation/NATIVE-0.9-80.md) kept source readable
and recovered the correct overload after sustained writes. Delaying
retries saved launches but sometimes extended the gap in verified paths.
Keep the default unchanged. Check actual build and save patterns on
the prepared Serilog project before adopting a delay on track 7.

## 0.9 cycle 79 · C# refresh during builds

The [installed replay](navigation/NATIVE-0.9-79.md) found repeated
Roslyn launches during output writes even without MCP requests. A
flag under either output directory switched the executed overload.
Keep directory membership checks. Test coalescing repeated refreshes
on track 7 with the same correctness and recovery controls.

## 0.9 cycle 78 · Conditional C# build inputs

The [installed comparison](navigation/NATIVE-0.9-78.md) exposed stale
verified paths when an existence check switched a Compile item without
changing any captured file. The C# monitor now includes a directory
digest in snapshot identity. Check whether output writes can keep
the monitor from publishing a fresh result.

## 0.9 cycle 77 · Nested C# project references

The [nested replay](navigation/NATIVE-0.9-77.md) switched overloads
when a previously absent targets file appeared. Three unrelated edits
also invalidated the graph. Keep the current broad capture until the
monitor can detect new inputs outside the previous build. Check
conditional membership driven by untracked filenames next.

## 0.9 cycle 76 · Nested C# entry project

The [installed comparison](navigation/NATIVE-0.9-76.md) matched the
compiled overload in all four shared settings states. Explicit entry
selection is worth pursuing. The monitor captured 14 files for eight
evaluated inputs. An unrelated edit invalidated a valid generation.
Keep the broad check until tests cover real references and new inputs.

## 0.9 cycle 75 · Inherited C# build inputs

The [installed comparison](navigation/NATIVE-0.9-75.md) exposed eight
stale overloads in cycle 74. Parent settings now suspend verified
paths. Removal restores them in an already active session. Check
whether a separately trusted repository can capture shared settings
while keeping a single nested project as the build entry.

## 0.9 cycle 74 · Five-family regression check

The [installed replay](navigation/NATIVE-0.9-74.md) retained 75/136
structural and 131/136 verified pairs, with 215/221 physical sites
bound. All six missing sites involve TypeScript member dispatch.
Each worker recovered after a forced delay. Check inherited C# inputs
next because an external setting can change a target without changing
the caller. Keep tool distribution and mixed roots queued.

## 0.9 cycle 73 · Python re-export reassignment

The [Pyright replay](navigation/NATIVE-0.9-73.md) found references
shared by two modules exporting the same function. Matching the module
definition and write highlight avoided two incorrect destinations.
One valid conditional path was also withheld. Review all five families
against the installed baseline before setting the next release priority.

## 0.9 cycle 72 · Python diagnostic isolation

The [paired replay](navigation/NATIVE-0.9-72.md) retained 39 correct
calls with a narrower diagnostic check, but a package initializer
redirected two others and a third caller failed to import. Keep the
whole-project check. A valid flag change also triggered reassignment
without a diagnostic.

## 0.9 cycle 71 · Python analysis scope

The [Python comparison](navigation/NATIVE-0.9-71.md) found that Pyright
analyzed both same-named modules and a file outside the runtime import
graph. Import selection cannot establish file exclusion. This completes
the first membership check across the five families. Go, C# and
TypeScript can report exclusions with suitable helpers. Rust and Python
leave membership unknown.

## 0.9 cycle 70 · Rust build membership

The [Rust comparison](navigation/NATIVE-0.9-70.md) found a function
loaded by `include!` that a linked program could call even though
SCIP omitted its file. Rust retains ordinary path misses. Revisit
`outside-build` only with evidence covering the selected build's
source files.

## 0.9 cycle 69 · TypeScript and TSX program membership

The [installed replay](navigation/NATIVE-0.9-69.md) showed why neither
root names nor captured inputs can identify the TypeScript program.
An imported TSX file stayed eligible despite `exclude`. Another was
read during ordinary capture but only joined the program after an
import edit. The updated helper exports the compiler's file set with
calls.

## 0.9 cycle 68 · C# build membership

The [C# replay](navigation/NATIVE-0.9-68.md) found an MSBuild import
ending in `.cs` among the hashed inputs. The helper now reports actual
Roslyn documents separately. Their union matched MSBuild and supported
the same exclusion status as Go.

## 0.9 cycle 67 · Go path coverage and retries

The [paired replay](navigation/NATIVE-0.9-67.md) showed that
`outside-build` stops a status-only retry loop without interrupting
a cold start or refresh. Go now publishes the compiler selection with
its call graph. Check C# next, where the adapter already validates an
evaluated file list against the export.

## 0.9 cycle 66 · Go build membership

The [offline prototype](navigation/NATIVE-0.9-66.md) kept the validated
file set with one generation. Nested modules and build constraints
became distinguishable from ordinary misses, including for a via
symbol. A selected file with no outgoing calls remained eligible.
No new Go queries were needed. Check retry behavior before adoption.

## 0.9 cycle 65 · Mixed workspace boundaries

The [mixed-root replay](navigation/NATIVE-0.9-65.md) found no false
cross-project paths among the three siblings. Explicit sessions
isolated their generations. A nested Go module was visible to the
outer watcher but absent from its build. A real call there returned
the same response as a missing in-build path. Check build membership
before introducing routing or reducing the input inventory.

## 0.9 cycle 64 · Installed selection for all five families

The [installed replay](navigation/NATIVE-0.9-64.md) extended managed
selection to Go, C# and Python. Missing and linked required files
kept the affected sessions structural even with working fixed copies.
Existing sessions retained their selected tools through rollback and
returned fresh source after edits. Keep the single-manifest rule
while establishing a mixed workspace baseline.

## 0.9 cycle 63 · Remaining tool families

The [offline rehearsal](navigation/NATIVE-0.9-63.md) matched the
82 fixed case outcomes for Go, C# and Python. The three families
kept their selected directories through activation and rollback.
Roslyn passed its startup probe without the build host DLL, then
failed on the first analysis. Add the file check for managed copies.
Keep the SDKs and caches external and retain the explicit project grant.

## 0.9 cycle 62 · Installed family selection

The [packaged selector](navigation/NATIVE-0.9-62.md) now reads only
the Rust or TypeScript pointer for the chosen project. New servers
follow switches and rollbacks. Active sessions retain their paths.
Missing pointers preserve the fixed layout. A failed selection leaves
structural navigation available. Keep provisioning outside navigation
and check the helper boundaries for the remaining families.

## 0.9 cycle 61 · Independent tool activation

The [family replay](navigation/NATIVE-0.9-61.md) separated the Rust
analyzer and decoder from the TypeScript compiler and driver. Failed
staging no longer blocked the other family. Across three saves per
project, all ten checks in existing sessions returned fresh paths
from the selected directories. Keep host SDKs stable and test the
same selection rules in a wheel.

## 0.9 cycle 60 · Versioned tool activation

The [activation replay](navigation/NATIVE-0.9-60.md) kept each running
server on its original installation through a switch and rollback.
All ten checks after edits returned fresh verified paths and current
source. A TypeScript metadata mismatch blocked the combined update
for both families. Separate their activation while retaining the
existing trust checks and stable host dependencies.

## 0.9 cycle 59 · Tool identity at launch

The [launch replay](navigation/NATIVE-0.9-59.md) separated the
decision to start a process, evidence that a replacement ran and
publication of a verified path. Entry-file checks missed five
dependency changes. Watching the sampled files stopped those launches
when replacement preceded the check. Keep managed versions side by side
and mutable external discovery experimental. Retain the five-family
scope, mixed-root work and TypeScript memory experiments.

## 0.9 cycle 58 · Tool replacement during a session

The [running session](navigation/NATIVE-0.9-58.md) used the original
Rust executable for SCIP and a replacement for LSP under one version
label. TS rejected the incompatible module on the next edit. The
research check withheld both paused jobs and preserved structural
source. Keep upgrades separate from active installations. Check the
remaining interval before LSP launch and the scope of dependencies
before enabling mutable external tools.

## 0.9 cycle 57 · Host tool discovery

The [installed comparison](navigation/NATIVE-0.9-57.md) reused an
external rust-analyzer and TypeScript package without duplicating
59.56 MiB of files. Both came from trusted local caches. The default
rustup proxy and global npm directory could not supply them. Preserve
fixed locations until replacement during an active session is understood.
Keep the SCIP decoder, TypeScript script and missing components in the
distribution plan. Continue to track mixed roots and worker memory separately.

## 0.9 cycle 56 · Host provisioning

All five SDKs or runtimes were present. The [offline replay](navigation/NATIVE-0.9-56.md)
still needed separate components. Controlled replacement and restart
restored five verified paths. The original 158 control rows matched.
Compare existing host installations before adding distribution logic.
Keep managed upgrades, rollback and mixed roots separate.

After [idle eviction](navigation/NATIVE-0.9-56.md#language-service-after-idle-eviction)
the service won 5/12 first requests and 33/36 subsequent requests.
Test a shared memory limit across active roots with complete captures.
Retain the fresh compiler for selective discovery.

## 0.9 cycle 55 · Installed backend readiness

The [installed control](navigation/NATIVE-0.9-55.md) verified 131/136
pairs across five prepared projects. Only two original layouts selected
an analyzer. Prioritize provisioning and project selection. On TypeScript
6.0.3, keeping Node alive brought median save-to-path time from 525 to
354 ms. Language Service reuse brought it to 262 ms and retained about
119 MiB more JS heap. Keep fresh compilation in production and repeat
the [comparison for each version](#typescript-version-comparison).

## 0.9 cycle 54 · TypeScript compiler-selected inputs

The [bounded replay](navigation/NATIVE-0.9-54.md) compared a fresh
program with three Language Service strategies. Both retained programs
requested three obsolete declarations after a redirect. An inactive
file with invalid bytes or a size at the input cap blocked recovery.
Clearing the semantic cache matched all ten fresh captures but held
189 MiB of JS heap. Keep the existing fresh compiler for discovery.
Return to the [release scope](#proposed-090-language-scope).

## 0.9 cycle 53 · TypeScript worker lifetime

The [research worker](navigation/NATIVE-0.9-53.md) reduced median
save-to-path time from 525 to 248 ms on eight TSX edits per arm.
The first edit after eviction took 499 ms. Idle shutdown removed the
process while the published graph remained usable. Resident memory
reached 782 MiB in the mixed fixture samples. Keep production on the
existing helper while validating compiler-selected reads.

## 0.9 cycle 52 · TypeScript Language Service

The [offline comparison](navigation/NATIVE-0.9-52.md) reproduced two
stale targets and one failed recovery with versions alone. Invalidating
resolutions on changes to membership or JSON content matched fresh
compiler results throughout. Warm median analysis fell 39% on TS/TSX
and 34% on the codec. The service retained about 122–128 MiB of
additional JS heap. Keep the cycle 51 wheel as the installed control.

## 0.9 cycle 51 · TSX call evidence

The [installed replay](navigation/NATIVE-0.9-51.md) passed six valid
generations across both capture strategies. An invalid edit withdrew
verified paths while source stayed available. The five-language control
matched all 158 comparison rows. One Language Service instance followed
the initial state and three edits. Definition lookup also returned a component
and a callback passed by value. Keep explicit call checks in the adapter.

## 0.9 cycle 50 · Python package evidence

The [package replay](navigation/NATIVE-0.9-50.md) found the same
references, highlights, call destination and file dependencies for
two bindings with different runtime targets. Keep the cycle 49
module check. The idna batch retained 54 direct calls and all 19
labelled sites. All 158 five-language comparison rows matched.
The TypeScript helper already found an ordinary call inside JSX when
given the full input. The installed selector declined the TSX project.

## 0.9 cycle 49 · Python import evidence

The [installed replay](navigation/NATIVE-0.9-49.md) stopped publishing
the two external re-export paths across package and stub changes.
The adapter follows Pyright's highlights, module definitions and
references to the local implementation. Two idna sites lost their
verified status because the intermediate module remained unknown.

## 0.9 cycle 48 · Python environment selection

The [installed replay](navigation/NATIVE-0.9-48.md) matched CPython
in two stable environments. Replacing or removing a host package
left the old generation available. Restarting captured the change,
but a contradictory stub still sent a fresh session to the wrong
runtime target. Keep the selector narrow while testing whether
Pyright can establish the import chain behind a local call.

## 0.9 cycle 47 · C# target framework selection

The [installed replay](navigation/NATIVE-0.9-47.md) withdrew verified
paths on a dual restore and recovered on each single target. All 581
direct calls agreed across two prepared Serilog builds. A separate
fixture proved that a shared site can change its destination. Keep
builds separate and require a trusted signal before selecting among
multiple frameworks.

## 0.9 cycle 46 · C# conditional signatures

The [Roslyn replay](navigation/NATIVE-0.9-46.md) bound 581/581
calls on the prepared Serilog project. The installed control switched
the caller and target together across three generations. Keep the
active handle and physical block separate from the structural index.
The installed selector still requires one restored target framework.

## 0.9 cycle 45 · Rust trait evidence

The [receiver edit](navigation/NATIVE-0.9-45.md) changed the executed
method while generic and dynamic calls still pointed to the same trait
declarations. The adapter now preserves confirmed declarations as a
separate role. Implementation candidates and disagreements remain
outside verified paths. The original 358 memchr call sites stayed
in the batch.

## 0.9 cycle 44 · Rust toolchain coverage

All 88 historical Rust paths survived [four toolchain states](navigation/NATIVE-0.9-44.md).
The wider library comparison found four memchr sites that needed
rust-src and six matchit sites that also needed complete standard
library metadata. Check both during host setup. A failed check
cannot identify which calls are missing. Preserve verified evidence
and keep this diagnostic outside navigation.

## 0.9 cycle 43 · Rust call sites in matchit

The [three-cache replay](navigation/NATIVE-0.9-43.md) isolated a
dependency of rust-analyzer on offline standard library metadata.
Withholding one registry entry reproduced all six missing sites.
The installed comparison retained 131/136 pairs and gained six bound
sites, reaching 215/221. Keep library and integration-test counts
separate. No adapter or build selection change was needed.

## 0.9 cycle 42 · Installed TypeScript discovery trial

[Trusted POSIX projects](navigation/NATIVE-0.9-42.md) can retain
verified paths above the whole-tree byte cap with a bounded inventory
and the updated external helper. The installed server rejected stale
results and recovered from dependency changes. Small-tree controls
retained eleven generations. The next cycle returns to the Rust site
gaps identified by the five-language comparison.

## 0.9 cycle 41 · TypeScript discovery without fixture assumptions

The [reusable compiler host](navigation/NATIVE-0.9-41.md) kept file
names visible while requesting only the required content. Descriptor
checks rejected a directory replaced during a read. An invalid
dependency withdrew evidence when selected and recovered after repair.
Keep the installed selector unchanged until the lifecycle trial.

## 0.9 cycle 40 · Bounded TypeScript project membership

The [research callback](navigation/NATIVE-0.9-40.md) rechecked
membership and selected bytes before publication and reuse. It
discarded a stale export selection and recovered from missing and
incompatible dependencies. The installed selector remains unchanged.
The next step removes fixture assumptions and checks the boundary
between compiler requests and project reads.

## 0.9 cycle 39 · Compiler inputs for larger TypeScript projects

[TypeScript](navigation/NATIVE-0.9-39.md) read seven files in both
the small and full dependency trees. Missing paths and directory
membership affected selection. A nested tsconfig.json escaped all
compiler checks, and a nearer package boundary hid a required root
manifest. Keep the installed limits while testing bounded membership
checks and background rediscovery.

## 0.9 cycle 38 · TypeScript dependency layouts

[Small installed trees](navigation/NATIVE-0.9-38.md) can supply package
declarations while local calls remain verifiable. Whole-tree capture
detects new candidates and deleted declarations. The larger tree
containing TypeScript exceeded the existing byte cap. Next check
whether compiler-observed inputs and failed lookups suffice for a
bounded replay. The other language and dispatch work remains queued.

## 0.9 cycle 37 · TypeScript member calls

The [compiler and execution comparison](navigation/NATIVE-0.9-37.md)
found that even a locally constructed writer could have its methods
replaced by a helper. All six sites retained one implementation result.
Keep the adapter unchanged. The fixed sample retained 131/136 verified
pairs. Next isolate TypeScript project selection with installed packages.

## 0.9 cycle 36 · C# constructor calls

[Roslyn and compiled controls](navigation/NATIVE-0.9-36.md) selected
the same explicit overloads. Constructor calls retain the indexed
object-creation kind and can refine a reference to their own type.
The verified graph reached 131/136 on the five prepared roots.
Keep structural support for unsupported projects. Check TypeScript
member calls next and track the 13 conditional C# binding gaps separately.

## 0.9 cycle 35 · Python method callers

[Pyright and CPython](navigation/NATIVE-0.9-35.md) agreed on four
idna calls from ordinary methods to module functions. The installed
server followed import edits, withdrew paths during a failure and
recovered. The fixed sample reached 130/136 verified pairs. Check
the C# constructor loss next. Five TypeScript member pairs and
broader project layouts remain open.

## 0.9 cycle 34 · Coverage across five languages

The [installed comparison](navigation/NATIVE-0.9-34.md) found 75
structural and 126 verified direct paths on 136 pairs. Rust contributed
42 of 56 gains. All five losses occurred before binding, four in Python
and one C# constructor. Both arms missed five TypeScript member pairs.
Keep structural support while validating method callers and expanding
project selection separately. Revisit conditional C# declarations after
isolating the 13 invalid bindings outside this sample.

## 0.9 cycle 33 · Trusted Python projects

The [installed server](navigation/NATIVE-0.9-33.md) followed a
cross-file call in idna and confirmed the shifted call site after
editing the source. It tracked imports, stubs and search paths and
recovered from a missing module and a local environment change.
All five languages now have installed server controls. Next measure
how much of each project and its calls these controls represent.

## 0.9 cycle 32 · Python call evidence

The [explicit Pyright replay](navigation/NATIVE-0.9-32.md) matched
CPython on three import selections in seven generations. Removing and
restoring a stub changed path admission. A broken import withdrew
evidence and a late result could not replace the current generation.
Next verify the installed server and preserve all four previous controls.

## 0.9 cycle 31 · Trusted TypeScript projects

The [installed server](navigation/NATIVE-0.9-31.md) verified a path
in sourcemap-codec. Changes to package metadata, inherited configuration
and candidate files moved the same call between implementations. The
trial covers bounded, self-contained projects. Keep dependency trees,
TSX, project references and broader dispatch open. Next verify Python
call evidence with Pyright.

## 0.9 cycle 30 · TypeScript call evidence

The [explicit compiler replay](navigation/NATIVE-0.9-30.md) followed
two calls through an alias and a barrel to the selected overload body.
All seven generations matched their fixed routes. Broken configuration
withdrew evidence and a late answer could not replace the current route.
Next verify project selection and cancellation through installed stdio.

## 0.9 cycle 29 · Trusted C# projects

The [installed server](navigation/NATIVE-0.9-29.md) followed a real
Serilog call chain and refreshed local SDK project inputs. It kept the
same two tools and exact-root trust decision. The worker recovered from
missing imports and restore assets. Keep broader solution support and
tool distribution open. Next verify TypeScript call evidence.

## 0.9 cycle 28 · Roslyn call evidence

The [C# replay](navigation/NATIVE-0.9-28.md) verified a two-hop route
across a project reference and a direct call after a dependency or
import edit. Interface and virtual declarations stayed outside the
graph. A compiler error withheld the entire batch. The caller still
supplies the evaluated build. Next automate that step for one trusted
project and repeat the installed server checks.

## 0.9 cycle 27 · Trusted Rust workspaces

The [wheel replay](navigation/NATIVE-0.9-27.md) exercised the same
host trust decision on Rust. Changing only Cargo features switched a
cross-crate route. Invalid inputs withdrew verified paths while the
structural peer remained available. Keep the two refresh times separate.
Next establish call evidence for Roslyn before exposing C# paths.

## 0.9 cycle 26 · Trusted Go modules

The [wheel replay](navigation/NATIVE-0.9-26.md) used the ordinary
stdio entry point. Grant trust to a project once and let Synapse
choose local analysis. The cold module and edit controls passed with
unchanged tool schemas. The two clients retained separate path evidence.
Keep the helper separate during the Rust trial. Automatic provisioning
and mixed-language routing remain open.

## 0.9 cycle 25 · Backend paths over stdio

The [stdio replay](navigation/NATIVE-0.9-25.md) reproduced the in-memory
paths. Closing a client during Rust analysis left the structural peer
and its watcher running. A new session recovered the verified route.
The launcher still knows the fixture inputs. Test explicit activation
on one real Go module from an installed wheel next.

## 0.9 cycle 24 · Explicit backend paths through MCP

The [MCP integration control](navigation/NATIVE-0.9-24.md) verified
direct and via requests on Rust and Go while another server kept
structural behavior. Mixed selectors and stale results exposed no
hops. Test stdio process ownership and shutdown next.

## 0.9 cycle 23 · Rust workspace features

The [workspace replay](navigation/NATIVE-0.9-23.md) switched both
directions across a crate dependency. The producer checks non-default
features with Cargo because rust-analyzer returned a default call for
a rejected request. Exercise the path at the MCP boundary next with
explicit activation in a controlled server.

## 0.9 cycle 22 · Roslyn project inputs

The [import replay](navigation/NATIVE-0.9-22.md) changed a transitive
MSBuild property without touching the caller or either project file.
The updated declaration matched the independent compiler. Keep external
inputs and newly activated imports on the explicit invalidation list.
Next verify Rust paths across workspace feature changes.

## 0.9 cycle 21 · Go path replay

The [three-module comparison](navigation/NATIVE-0.9-21.md) found 349
structural coverage misses. The internal provider recovered all 349.
Examples accounted for 330. Relative to release compact fallback,
provider replies cost 26.3% less overall and 1.8% more outside examples.
Keep recovery hints queued until free-start tasks show a remaining gap.
Check C# build input tracking next.

## 0.9 cycle 20 · Go dependency coverage

The [dependency control](navigation/NATIVE-0.9-20.md) verified local
paths across cached imports and an editable replacement. In google/uuid
v1.6.0, 52 emitted static calls bound to indexed sites. Measure recall
and wrong targets with an independent, fixed path replay next.

## 0.9 cycle 19 · Go package evidence

The [local Go control](navigation/NATIVE-0.9-19.md) reproduced compiler
results across a receiver change and build switch. Exact declaration
ranges distinguished the main function from its package. External
imports currently withhold the graph. Test that boundary next.

## 0.9 cycle 18 · Roslyn project context

The [two-project control](navigation/NATIVE-0.9-18.md) opened the
compiler-selected declaration across an SDK project reference. An
absent reference and a late reply both withheld stale targets.
The structural watcher served edits in 78–178 ms. Project loading
still runs on every query. Keep activation explicit and test Go next.

## 0.9 cycle 17 · Direct Roslyn point queries

The [C# control](navigation/NATIVE-0.9-17.md) used the same evidence
and freshness contract as Rust. A dependency edit changed one selected
declaration and preserved the other overload. The live watcher rejected
a late reply. Project evaluation and references remain open.

## 0.9 cycle 16 · Rust refresh after an ordinary save

The [live Rust driver](navigation/NATIVE-0.9-16.md) saw the new body
in 91–96 ms and the verified path in 4.58–5.38 s on three ordinary
saves. A late index now delays site selection without rerunning the
export. Keep this control for later scheduling work. Next exercise the
same freshness rules with direct Roslyn queries.

## 0.9 cycle 15 · Explicit Rust producer

The [local producer](navigation/NATIVE-0.9-15.md) selects references
and declaration coordinates from the structural index. A broader file
set reproduced the cycle 14 routes and exposed trait candidates that
remain excluded from paths. Keep activation explicit. Next verify the
ordering of structural and semantic updates under ordinary saves.

## 0.9 cycle 14 · Internal path inspection with live evidence

The [internal reader](navigation/NATIVE-0.9-14.md) shares the existing
bounded path search and checks each provider hop in one structural read
snapshot. The live generation reproduced the isolated routes without
modifying structural relations. Keep analyzer execution explicit while
moving the research producer into the package.

## 0.9 cycle 13 · Rust path replay

The [fixed sample](navigation/NATIVE-0.9-13.md) verified 205 hops on
the original host build. Removing one call withdrew four paths. A
target switch restored those paths through an active branch and removed
four others. Keep the public graph unchanged until internal navigation
can validate live evidence throughout a read.

## 0.9 cycle 12 · Rust build membership at the use site

The [fixed replay](navigation/NATIVE-0.9-12.md) paired rust-analyzer
SCIP with its outgoing call hierarchy and inactive-code diagnostics.
Matching the Cargo build settings corrected the miri target in bytes.
Source stayed available during fresh analysis. Keep the provider
explicit and test bounded paths before admitting edges to navigation.

## 0.9 cycle 11 · Independent semantic refresh

The [local replay](navigation/NATIVE-0.9-11.md) verified three edits
against disabled and clean structural controls. Source remained visible
while a separate producer refreshed. A previous generation could not
supply current evidence. Keep deployment explicit and distinguish
freshness from proof that a call belongs to the selected build.

## 0.9 cycle 10 · Backend contract and Rust import

The [core contract](../docs/architecture.md#initial-backend-contract)
connects local Rust SCIP and direct Roslyn facts to bounded inspection.
[Five Rust projects](navigation/NATIVE-0.9-10.md) reproduced the
configuration controls. Preserve the existing structural edit path.
Measure structural and semantic freshness separately. Defer performance
optimization of the new architecture until its lifecycle is implemented.
Keep watcher correctness and regression checks active during development.

## 0.9 cycle 9 · Native evidence and paths

[Cycle 9](navigation/NATIVE-0.9-09.md) accounts for all 1,073 earlier
gaps. 772 pairs matched at least one configuration, only three in the
default host library. The remaining 301 calls belonged to closures or
initializers. Filtering imported owners reduced unsupported routes
from 33 to three across 2,512 questions. All three used an inactive
memchr call. The direct Roslyn control recovered after a dependency
edit. Four paired questions passed behavior grading in both arms,
but exact sites fell from 10/10 to 9/10. Keep the structural fallback
and check build membership at the use site before promotion.

## 0.9 research · Native semantic adapters

2026-12-14, v0.8.0 (`99a123c`). The [native comparison](navigation/NATIVE-BACKENDS.md)
raised matching Rust caller and target pairs from 319 to 1,824 of 2,502
in the filtered union and from 25 to 337 of 360 on eight additional
crates. Another 1,073 candidate sites initially lacked comparable labels. The
[type study](navigation/SEMANTIC-BACKENDS.md) found that eight of eleven
exact internal Python links survived default projection. Evaluate binding
quality and visible evidence separately. The [shared binding check](navigation/evidence09.py)
exercises the common contract on both providers.

## 0.9 cycle 8 · Valid compact requests

[Compact wording A/C](benchmarks/GUIDANCE08.md) · Both arms passed
32/32 answers and 76/76 sites. Each completed 20/20 useful compact
batches. The reminder added 160 setup tokens against one observed
56-token failure in A. Total cost fell 0.66%, driven by different
orient queries. Free-start savings reversed between blocks for both
models. Keep the v0.8.0 text. [Require full gateway output](benchmarks/CODEX_AB.md#run-the-solvers)
and check solver receipt before scoring.

[Cycle 9](navigation/NATIVE-0.9-09.md) returns to
track 6. The [Go recovery study](NEXT.md#queued--why-paths-fail-in-go)
remains queued for tracks 6 and 9.

## 0.9 cycle 7 · Stopping after sufficient evidence

[Global guidance A/B](benchmarks/GUIDANCE07.md) · Both arms passed
24/24 answers and 56/56 evidence sites. Cost fell 7.28% overall,
with eight fewer calls on a single solved control. Free starts saved
0.90% at 33 calls per arm. Sol saved 5.41% while Astra spent 4.00%
more. Both reversed direction between blocks. Keep the global snippet
unchanged. Check stopping on new paired contexts before promotion.

Four of 34 compact attempts failed, split between focus conflicts
and single-handle requests. [Cycle 8](benchmarks/GUIDANCE08.md)
tested the parameter constraint independently.

## 0.9 cycle 6 · Warm navigation and freshness

[Warm replay and watcher comparison](engine/PROFILE-0.9-06.md) · The
SQLite variant kept all 162 replies byte-identical with 2,754 SELECTs
per pass. Median paired elapsed fell 4.06%, but the seven-pass series
reversed and isolated count queries saved only 1.20%. Keep it offline.

On macOS, both backends saw 12/12 markers each and all eight final
indexes matched clean builds. Native events cut mixed-root median
latency from 1,682 to 104 ms. Host CPU rose from about 0.74% to 11%
of one core. Retain opt-in events. Test longer traces on both macOS
and Linux before revisiting the default. [Cycle 7](benchmarks/GUIDANCE07.md)
measured global guidance and stopping behavior.

## 0.9 cycle 5 · Line windows and sequential reading

[Fixed paired A/C](benchmarks/GUIDANCE05.md) · Sol and Astra already
used line on every eligible task in A. Both arms passed 24/24 joint
checks. C added four setup tokens, shifted free-start cost by −0.71%
with opposing block directions, and raised overall exchange from
79,655 to 82,443 tokens. Calls rose from 47 to 50. Excluding the UUID
stop control leaves +0.18%. Keep the v0.8.0 description. The cheaper
targeted replay did not translate into an adoption gain.

Keep compact parameter validity separate from placement and stopping tests.

## 0.9 cycle 4 · Guidance delivery and safe upgrades

[Release replay and client probe](GUIDANCE-0.9-04.md) · Across 22
adapters, all 16 global snippets matched after the v0.7.0 switch.
All 21 project snippets and 37 skills needed explicit refresh. All
74 v0.8.0 copies were current. Dry runs and repeat installs left file
bytes and modification times unchanged. The CLI now checks known
renderings, guards edited files and honors the global force flag.
There is no automatic refresh.

Codex rendered both instructions (+1,039 tokens) and listed the skill
(+36 with normalized paths). The two-tool gateway setup remains 1,394
tokens. Keep those measurements separate. [Cycle 5](benchmarks/GUIDANCE05.md)
tests one inspect description change before considering wider placement.

## 0.9 cycle 3 · Wait only after checkout drift

[96 fixed-order trials](navigation/DIFF-0.9-03.md) compared a 150 ms
quiet period before launch with the same wait on retry. Moving the
wait saved about 160–195 ms on quiet requests, raised retries from
18 to 32 and reduced final answers from 36/48 to 33/48. All 69 final
answers matched clean builds. Keep both policies offline. Revisit
scheduling on independent edit traces and retain writer-only controls.

Reproduce with `SYNAPSE_REVIEW_090_03_PAIRS=2 .venv/bin/python -u -m pytest -qs
research/navigation/test_review82.py`. The two trials per arm per condition
do not establish a default. [Cycle 4](GUIDANCE-0.9-04.md)
starts the delivery audit before any instruction rollout.

## 0.9 cycle 2 · Waiting for quiet before Git review

[Paired starts](navigation/DIFF82.md) on the v0.8.0 production code
at `235d87a` used one immediate retry on explicit drift. The scheduler
had no signal for the last edit. On Linux, waiting up to 1.5 s for
150 ms of quiet increased final answers from 11/24 to 16/24 and reduced
retries from 15 to 8. On APFS, final answers rose from 12/24 to 18/24.
Quiet median latency rose by 138–197 ms across both platforms.
Spaced edits could still supersede an answer. Keep the tool offline.

Reproduce with `SYNAPSE_REVIEW82_PAIRS=2 .venv/bin/python -u -m pytest -qs
research/navigation/test_review82.py`. These are generated fixtures
with two trials per arm and condition. [0.9 cycle 3](navigation/DIFF-0.9-03.md)
moved the wait to the retry to spare quiet requests.

## 0.9 cycle 1 · Git review during edits

[Paired worker trials](navigation/DIFF81.md) on the v0.8.0 code at
`235d87a` compared reuse with direct private rebuilds. On Linux overlayfs
without reflinks, reuse reduced median time to the final checkout across
both sizes and all five edit schedules. Continuous writes defeated all
four initial copies. Every active trial in both arms required a retry.
All 16 Linux reuse retries verified after the burst. The longest write
with reuse reached 37.8 ms. Writer isolation needs further measurement.

Reproduce with `SYNAPSE_REVIEW81_PAIRS=2 .venv/bin/python -u -m pytest -qs
research/navigation/test_review81.py`. Two trials per cell on generated
repositories give no reliable edit-rate threshold. Keep review offline.
[0.9 cycle 2](navigation/DIFF82.md)
compares immediate startup with waiting for quiet.

## Eightieth cycle · Stable 0.8.0

[Published](https://github.com/Locker-Room-Tools/synapse/releases/tag/v0.8.0)
from `99a123c` after [all 12 CI checks](https://github.com/Locker-Room-Tools/synapse/actions/runs/49193987606)
passed. The [release workflow](https://github.com/Locker-Room-Tools/synapse/actions/runs/49194428765)
published the wheel and source distribution to PyPI. The installed wheel
reported 0.8.0. All 256 package files matched the local build and the
source distribution digest matched the GitHub asset. Schema 8 and
writer contract 43 remain current at this baseline.

[0.9 cycle 1](navigation/DIFF81.md)
resumes the offline Git review work from cycle 58.

## Seventy-ninth cycle · Default shared host and release scope

Based on `9c335ae`. Default automatic watchers share one process on macOS
and Linux in `46b617a`. [Migration and rollback](../docs/installation.md#shared-automatic-watcher)
use separate stores so PID-only clients cannot signal the shared host.

- Verified a live dedicated writer can coexist with a fresh shared index.
  On macOS, isolated RC4 and RC5 indexes each reused one unchanged file,
  reindexed an edit and added an untracked file. Original bytes matched.
  A stop with a missing shared event session now fails safely. After a
  settings change, registration retries while the empty host exits.
- Python 3.14 with events passed 2,790 tests (20 skipped), Python 3.12
  without events passed 2,789 (21 skipped). Both reached 94% coverage.
  Ruff, strict mypy and a fresh wheel smoke passed. Two Go workspaces
  shared a PID with independent sessions. No host upgrade or tag.
- Linux arm64 with Python 3.14 and events passed 77 focused tests in
  an offline container using the built wheel. These included shared
  startup, crash recovery, concurrent repair and rebuild fallback.
  The native clone test skipped on this filesystem and passed on macOS.
- [Free-start trials](benchmarks/TRIAL79.md#agent-results) passed 6/6
  per arm and model. Visible exchange rose 1.97% for Sol and 6.22% for
  Astra. Neither cited an added declaration. [Disk probe](benchmarks/TRIAL79.md#disk-prototype)
  added 56 KiB across 1,007 files and matched rebuilds after nine edits.
  Keep both changes in research.

### Original 0.8.0 release boundary

Freeze features here. Check the full CI matrix, including the Windows
dedicated path. Verify the final versioned wheel and release notes before tagging.
Only release blockers should reopen this scope. Defer declaration work
and further navigation experiments to the next version.

## Seventy-eighth cycle · Declaration evidence

Based on `64de851`. [Offline probe](navigation/declarations78.py) in
`e560278`. The Duration bounds and Go UUID initializer lacked stored
references at the relevant uses. The probe adds up to two verified source
lines and leaves existing evidence intact. No default or index changes.

- [Fixed pairs](benchmarks/TRIAL78.md#agent-results) scored 10/10 per
  arm and model. Sol used 15.51% fewer visible tokens and 18 → 13 calls.
  Astra used 10.14% fewer and 20 → 13 calls. Six questions explicitly
  asked for declarations. The four controls cost about 1.3% more.
- [Broader replay](benchmarks/TRIAL78.md#cost-outside-the-trial) added
  1.63 tokens per inspection across 4,057 requests. Only 183 changed.
  On 174 historical inspections the probe added 0.37% reply tokens.
- [CPU](benchmarks/TRIAL78.md#cpu-and-preparation) rules out parsing
  on demand for now. Precomputed local lookups added 5.52 ms to 126.17 ms
  in a warm in-memory comparison. Production costs remain open.
- Python 3.14 with events passed 2,786 tests (20 skipped), Python 3.12
  without events passed 2,785 (21 skipped). Both reached 94% coverage.
  All 15 new checks passed on both versions. Ruff and strict mypy passed.

### Original cycle 79 plan · Precompute local declaration sites

- Reuse the indexing parse for C# const arguments and Go package names in
  returns. Keep these candidates separate from proven calls. Check shadowing,
  Unicode identifiers, ambiguous names, stale files, renames and deletions.
- Compare a disk-backed prototype with clean rebuilds after watch edits.
  Measure cold index CPU, database size and warm inspection overhead.
- Run fixed pairs with free orientation and fewer explicit requests for
  initializers. Count useful citations, redundant rows and follow-up reads.

## Seventy-seventh cycle · Optional compact triples

Based on `9fbfd33`, which restored fixed task order and alternating paired
assignments. Implemented in `6685644`. Compact inspection now accepts two
or three plain selectors. Default behavior is unchanged.

- [Fixed paired trials](benchmarks/TRIAL77.md#agent-results) passed 10/10
  per model and arm. Sol saved 4.78% of visible exchange tokens, with
  22 → 20 calls. Excluding two tasks with invalid baseline requests left
  1.85% savings. Astra saved 8.04%, with 18 → 19 calls due to an extra
  read of constant definitions. Both models kept hierarchy when needed.
- [Replay checks](benchmarks/TRIAL77.md#replay-checks) on 66 earlier
  requests saved 24.95% of reply tokens with matching source and relations.
  Median CPU fell 24.06% over 25 distinct requests. Latency was noisy.
  All 122 previous cycle 75 and 76 inspection replies were byte-identical.
- Python 3.14 with events passed 2,786 tests (20 skipped), Python 3.12
  without events passed 2,785 (21 skipped). Coverage rounded to 94% on
  both. All 279 research checks, Ruff and strict mypy passed.

### Original cycle 78 plan · Constants and follow-up evidence

- Audit the definitions agents opened manually after an inspection.
  Start with MaxDays, MinDays and jsonNull, then sample other repositories.
  Separate a missing reference from a reference dropped during projection.
- Compare a bounded literal declaration or handle against a second search.
  Require a resolved target and current source. Count any added tokens
  on tasks that do not need the value. Preserve source, calls and coverage.
- Use fixed paired blocks with fresh tasks and separate solver results.
  Include controls for ambiguous names, stale files, hierarchy and long
  initializers. Measure extra reads and avoid changing defaults on a
  handful of examples.

## Seventy-sixth cycle · Randomized instructions and three-symbol verification

Based on `a00ec3f`. [Runner and checks](benchmarks/trial76.py) in
`a054e60`. Keep the current server and tool descriptions.

- [Randomized guidance](benchmarks/TRIAL76.md#results) scored 24/24
  versus 23/24. Explicitly omitting focus with compact increased its use
  on verification pairs but raised overall calls 38 → 42. The visible
  token difference (+3.55%, two-sided randomization p = 0.425) changed sign
  without one NodaTime task. The lone miss was ambiguous whitespace.
- [Three symbols](benchmarks/TRIAL76.md#three-symbols) saved 26.05% of
  reply tokens and 25.29% of CPU on 40 fixed calls across 19 distinct
  triples. Source and relation groups matched. Three independent sibling
  controls lost necessary lists. Keep compact opt-in and triples offline.
- [Repeated orientation](benchmarks/TRIAL76.md#repeated-orientation)
  lost 20/40 required handles when searching just the first new name.
  Retaining new terms from prior source saved only 53 tokens over 12
  further retries. Keep broad queries available.

Python 3.14 with events passed 2,785 tests (20 skipped), Python 3.12
without events passed 2,784 (21 skipped). The two runtimes produced the
same schedule. All 278 research checks, Ruff and strict mypy passed.

### Original cycle 77 plan · Voluntary compact triples

- Compare current pairs with optional compact pairs and triples. Use
  fixed paired blocks following [the protocol](benchmarks/CODEX_AB.md).
  Include new source tasks, hierarchy controls and repeated orientations.
  Check joint accuracy, calls, incompatible options and lost handle use.
- Measure whether agents actually choose triples when they supply their
  own terms. Separate the cost of checking named constants from the cost
  of opening extra source, especially on NodaTime.
- Add a second solver family as a separate block if available. Keep the
  same frozen tasks and judge, report each model separately and avoid
  pooling runs as independent tasks.

## Seventy-fifth cycle · Free terms and orientation CPU

Based on `5ef7f12`. Implementation `07e9055`. No wire changes.

- [Ranking cost](benchmarks/TRIAL75.md#ranking-cost) reused existing keys
  and deferred fallback packing. All 830 replies were byte-identical.
  Median CPU fell 1.44% over five passes on 243 suffix queries. Wall p95
  rose 18.16 → 18.47 ms. The mixed sample was inconclusive.
- [Free queries](benchmarks/TRIAL75.md#free-queries) compared cycles 73
  and 74 on nine repositories in Python, Go, Rust and C#. Both passed
  20/20. Calls fell 59 → 56, visible tokens rose 1.81%. Both repeated
  orientation eight times. The 56 fixed searches cost the same in total.
- [Compact pairs](benchmarks/TRIAL75.md#compact-pairs) saved 33.85% of
  reply tokens on 12 fixed pairs. Every inspection used source focus,
  which is incompatible with compact mode. Replacing focus preserved
  the source and relations but lost hierarchy handles.
- [Shared qualifiers](benchmarks/TRIAL75.md#sharing-qualified-names)
  recovered all four missing overload groups. The schema cost outweighed
  savings on the free queries by 341 tokens. Keep this offline.

Python 3.14 with events passed 2,785 tests (20 skipped), Python 3.12
without events passed 2,784 (21 skipped). Both reached 94% coverage
rounded. All 275 research checks, Ruff and strict mypy passed.

### Original cycle 76 plan · Source verification and follow-up cost

- Blindly compare one explicit compact instruction for two known anchors
  against current guidance. Include hierarchy-dependent controls. Record
  incorrect combinations, retries, source coverage and later handle use.
- Measure three-anchor source verification separately. It accounted for
  40/59 inspections. Check how often siblings, parents or peers are used
  before considering any cheaper projection.
- Replay broad second orientations against a single newly discovered name
  and path scopes. Count lost evidence, ambiguity and subsequent calls,
  starting with UUID and NodaTime. Preserve the full fallback.

## Seventy-fourth cycle · Qualified suffixes and optional compact verification

Based on `fce0821`. Implemented both changes after separate blinded
trials. No new tools or budget changes.

- [Packed ranking](benchmarks/TRIAL74.md#preserving-exact-evidence)
  promotes complete, case-sensitive dotted suffixes. Restore exact hits
  in weak rows only if the resulting packed reply fits. Otherwise keep
  the original reply. Across 830 probes no visible exact match was lost.
  Main-list overload recall was 8 → 239 of 243 groups. All 486 full
  and bare-name controls were byte-identical. Median paired CPU rose
  3.11% on the suffix sample and 0.59% on the mixed sample.
- [Overload trial](benchmarks/TRIAL74.md#overload-navigation) passed
  12/12 per arm. Calls fell 42 → 35 and visible tokens fell 8.72%.
  Two NodaTime tasks accounted for the reduction in queries.
- [Voluntary compact mode](benchmarks/TRIAL74.md#voluntary-compact-inspection)
  appeared in 0 → 8 of 16 attempts. Both arms passed 16/16 in 40 calls.
  Visible exchange fell 3.07% including schema cost. Tool descriptions
  are now dedented consistently on Python 3.12 and 3.14.

Implementation commits `a70ad89` and `17265fc`. Python 3.14 with events
passed 2,783 tests (20 skipped), Python 3.12 without events passed
2,782 (21 skipped). Coverage was 94% on both. An additional row-cap
case passed separately on both versions. All 266 research checks
passed across runs after freezing cycle 67's original description.
Ruff and strict mypy passed.

### Original cycle 75 plan · Verify broader use and ranking cost

- Compare free first queries across several existing Python, Go, Rust
  and C# fixtures. Measure whether agents supply qualified names,
  access demoted rows correctly and avoid repeated orientations.
- Profile the second sort and render in suffix promotion. Try reusing
  rank keys and packing only when the visible order changes. Require
  byte-identical replies and preserve the fallback at hard limits.
- Four promoted pages exceed the cap by 11–37 characters. Each repeats
  three distinct qualified names across seven to nine rows. Test sharing
  redundant qualifiers while retaining disambiguation. Compare against
  file-scoped retries and charge any schema or follow-up overhead.

## Seventy-third cycle · Follow-up verification and overloaded methods

Based on `3b1963d`. [Inspection CPU](benchmarks/TRIAL73.md#engine-replay)
change `5268827` bounds savings on hypothesis and neutral group drops
when file indexes cannot change width. CPU fell 25.12% on eight-symbol
batches, 14.25% on the combined sample and rose 2.48% on triples.
All 23,695 replies were byte-identical and within budget.

- [Compact verification](benchmarks/TRIAL73.md#verification-pairs)
  passed 12/12 per arm at 26 calls each. The second inspection saved
  28.69%, the visible exchange 8.88%. Document this option for known
  pairs. The trial fixed the pair and mode. Adoption remains untested.
- [Qualified suffix ranking](benchmarks/TRIAL73.md#qualified-names)
  placed every overload in the main list on 8 → 243 of 243 competitive
  C# probes. One previously visible exact match disappeared. Keep the
  current ranker until that tradeoff is addressed.

Package tests passed on Python 3.14 with events (2,780 passed,
20 skipped) and 3.12 without events (2,779 passed, 21 skipped).
Coverage was 94% on both. All 263 research checks passed, including
the suffix ranking test run separately. Ruff and strict mypy passed.

### Original cycle 74 plan · Preserve exact evidence in orient

- Test adding back displaced exact matches using the actual packed
  character count. Start with YearMonthDayCalculator.GetYearMonthDay.
  Measure additional CPU and bytes, and reject misleading omission counts.
- Compare segment-aware ranking with the baseline on fresh blinded
  overload and cross-file tasks. Include targets that would be demoted.
  Track missing later-used handles, new queries and verification costs.
- Separately test voluntary choice of compact verification on two known
  symbols. Include tasks where structural context matters. Charge the
  extra instruction once per setup and count any recovery calls.

## Seventy-second cycle · Budget checks and voluntary batching

Based on `7eb6582`. [Engine change](benchmarks/TRIAL72.md#engine-replay)
`e2bbeb6` skips full JSON renders only when a sibling drop cannot bring
the response under budget. All 23,695 replies matched byte for byte.
On 60 eight-symbol requests CPU fell 47.23% and wall p95 fell
23.012 → 12.993 ms. Ordinary historical requests changed by +0.25% CPU.
The MCP contract is unchanged from cycle 71.

- [Mixed tasks](benchmarks/TRIAL72.md#mixed-tasks) passed both checks on
  16/16 attempts per arm. Every solver chose batches. Shared lists saved
  4.18% of reply tokens with actions fixed, including schema cost.
  Actual visible exchange rose 2.30% as calls rose 38 → 41. Additional
  verification on Serilog and NodaTime outweighed savings elsewhere.
- [Local handle dictionaries](benchmarks/TRIAL72.md#handle-dictionary)
  saved 2.40% of historical ordinary replies, 5.81% on the new actions
  and 11.03% on same-file batches. Keep this offline. A successful
  decoder round trip says nothing about agent choice of a follow-up.

Package tests passed on Python 3.14 with events (2,778 passed,
20 skipped) and 3.12 without events (2,777 passed, 21 skipped).
Coverage was 94% on both. All 260 research tests passed, including
the cycle 71 fixture check run separately. Ruff and strict mypy passed.

### Original cycle 73 plan · Cost of follow-up verification

- Replay the Serilog and NodaTime probes plus fresh multi-hop questions.
  Compare full and compact follow-up inspections with the same initial
  evidence. Track omitted proof, extra calls, exact sites and total cost.
- Measure qualified names competing with constants and file terms in
  orient. Check whether both overloads survive the first page before
  changing ranking. Include exact-name and cross-file controls.
- Profile the remaining full renders for hypotheses and relation groups
  on large batches. Account for file renumbering and provenance before
  claiming any upper bound. Require identical replies.

## Seventy-first cycle · Shared sibling arrays in MCP

Based on `7a691e1`. Reuse earlier identical same-file lists in MCP
after budget trimming and peer selection. Core defaults stay inline.
The [wire change](../docs/tools.md#synapse_inspect) is outside RC5.

- [Blinded comparison](benchmarks/TRIAL71.md#agent-comparison) passed
  16/16 per arm. Visible exchange fell 67,003 → 64,834 tokens (3.24%)
  including schema cost. Sharing cases saved 6.47% with equal calls.
  Two extra calls came from one single-symbol control.
- [Engine replay](benchmarks/TRIAL71.md#engine-replay) saved 8.46% of
  124 historical ordinary replies. Median paired CPU changed by +0.17%.
  Wall p95 rose from 1.571 to 1.647 ms. Direct parent and member pairs
  cost 1.63% more CPU on the timed sample.
- [Integrity](benchmarks/TRIAL71.md#integrity-checks) checked 22,903
  replies. Unchanged payloads were byte-identical. Restoring lists and
  the prior estimate recovered all original payloads. An estimate
  crossing a digit boundary now uses the shorter serialized length.

Implementation `d47b6cf`. Package suites passed 2,776 tests on Python
3.14 with events and 2,775 on 3.12 without events (20 and 21 skipped).
An additional estimate boundary test passed on both versions. All 253
research tests, Ruff and strict mypy passed.

### Original cycle 72 plan · Costs on mixed navigation tasks

- Test the integrated format on fresh tasks with voluntary batching and
  agent-chosen terms. Track how often identical lists occur outside
  structure-focused questions and whether savings offset schema cost.
- Profile repeated serialization and p95 on large same-file batches.
  Preserve final selection, class peers, omission counts and the hard cap.
- Measure remaining duplicate handle and declaration fields inside a
  single inspection. Keep compact references offline until decoding
  and follow-up handle selection are verified.

## Seventieth cycle · Source overlap and impact queries

Based on `030b803` with RC5 production code. Keep both new projections
offline and leave the installed guidance unchanged.

- [Source replay](benchmarks/TRIAL70.md#source-replay) saved 151 tokens
  across 127 agent inspections. In 6,849 path fallback replies there was
  no overlap. Direct container pairs saved 1.23% across 15,930 replies.
- [Identical sibling arrays](benchmarks/TRIAL70.md#sibling-arrays) repeated
  in 64 of 124 ordinary agent replies. Reusing the first array saved
  8.46% of those replies in offline replay. Both projections independently
  restored all 22,906 original JSON strings exactly.
- [Impact tasks](benchmarks/TRIAL70.md#impact-queries) passed 12/12 for
  both query sets. Targeted starts reduced evidence calls from 34 to 28.
  The visible saving was 7.15% overall and 0.14% excluding Click.

The research selection passed 250 tests plus a sibling round-trip check.
Ruff and strict mypy passed. No runtime or MCP contract changed.

### Original cycle 71 plan · Shared sibling arrays

- Compare exact same-file sibling reuse with the current RC5 representation
  on fresh multi-symbol questions. Include tasks requiring a sibling from
  a later symbol, reordered requests and single-symbol controls.
- Preserve omitted counts, order and scope. Check round trips with partial
  lists, different files, missing source and budget trimming. Measure
  ordinary inspection CPU, p95 and byte stability for unaffected replies.
- Include the decoding instruction in the visible cost and judge exact
  coordinates, repeat calls and behavior before changing MCP defaults.

## Sixty-ninth cycle · Free first queries on RC5

Released [0.8.0rc5](https://github.com/Locker-Room-Tools/synapse/releases/tag/v0.8.0rc5)
from `75b50ef`. The published wheel matched all 256 local package files.
The PyPI and GitHub source distributions had the same SHA-256.

- [Eight fresh tasks](benchmarks/TRIAL69.md#results) repeated twice passed
  16/16 per arm. Free selection saved 8.84% on first replies but cost
  2.80% more overall. The two blocks disagreed and removing pflag left
  a 0.10% saving. Keep the existing instructions.
- [Four repeat orientations](benchmarks/TRIAL69.md#what-the-extra-calls-did)
  supplied six new handles used immediately. No source was repeated
  between calls. One Rust inspection duplicated 18 lines within a reply.
- All 80 evidence requests and 32 setup replies replayed identically.
  The research suite passed 245 checks plus a new overlap and handle test.
  Ruff and strict mypy passed.

### Original cycle 70 plan · Nested source and endpoint selection

- Count overlapping verified source windows in multi-symbol inspections
  across languages. Separate identical spans, strict containment and
  partial overlaps. Measure metadata and source costs separately.
- [Replay the Rust case](benchmarks/TRIAL69.md#nested-source-in-one-inspection)
  while retaining the inner definition and relations. Require lossless
  reconstruction before considering any MCP representation change.
- Compare targeted registration and setter queries with broader parser
  searches on fresh impact questions. Track calls, cost and exact sites.

## Sixty-eighth cycle · Combined navigation cost against RC4

Compared `v0.8.0rc4` (`e39c742`) and `05d07d3` on ten fresh questions
in eight projects across C#, Go, Rust and Python. Keep packed orientation
and explicit compact inspection for the next release candidate.

- [Two paired blocks](benchmarks/TRIAL68.md#whole-tasks) passed 20/20 per
  version for behavior and ordered locations. Calls fell 54 → 53 and
  visible tokens including setup fell 91,505 → 81,859 (10.54%).
  Savings were 5.98% excluding the most expensive RC4 question.
- [Mode choice](benchmarks/TRIAL68.md#where-the-savings-came-from) varied.
  Three of four candidate route recoveries used compact. All eight
  audit attempts across versions stopped after the bounded path miss.
  Both RC4 Serilog traces reopened a class and repeated seven lines each.
- [Warm replay](benchmarks/TRIAL68.md#warm-service-time) matched all 107
  requests. Both versions needed a median two calls to first evidence.
  [Core CPU](benchmarks/TRIAL68.md#engine-replay) changed by −3.88% for
  ordinary inspection and +1.40% for orientation across three paired passes.
  The 6,849 ordinary replies matched byte for byte.

Python 3.14 with events passed 2,774 package tests (20 skipped).
Python 3.12 without events passed 2,773 (21 skipped). The research
selection passed 242 tests plus a new timing and overlap check.
Ruff and strict mypy passed. The isolated wheel indexed Click.

### Original cycle 69 plan · Let agents choose the first query

- Compare free first terms with fixed starts on fresh tasks. Include
  ambiguous names and missing terms. Charge repeated orientation, schema,
  guidance and recovery. Score behavior and exact locations separately.
- Check whether a visible intermediate handle lets agents solve routes
  like R1 with one batched inspection. Measure unnecessary evidence
  after the last required site, including class reads like R6.
- Keep the current defaults while measuring. Require repeatable savings
  across projects before expanding post-miss guidance.

## Sixty-seventh cycle · Packed MCP orientation and mode selection

Based on `2037fab`. The MCP tool now requests packed orientation. A
`match_fields` array describes ranked and weak rows. Core requests keep
object rows by default. Inspection guidance specifies exactly two endpoints.
The installed RC4 remains unchanged.

- [Engine replay](benchmarks/TRIAL67.md#engine-replay) saved 14.45% of
  reply tokens at +1.33% median CPU on 6,180 probes. All decoded exactly.
  Reusing surviving rows avoids reparsing the original JSON and avoids
  extra SQL. Schema cost changed from 732 to 717 o200k_base tokens.
- [Fresh lookups](benchmarks/TRIAL67.md#fresh-orientation-tasks) passed
  6/6 in both arms. First replies fell 18.62%, visible exchange fell
  4.94% and calls rose from 13 to 14. The extra read repeated source
  already present. The benefit held on all six tasks.
- [Voluntary compact mode](benchmarks/TRIAL67.md#voluntary-inspection)
  initially cost 6.65% more. A single-symbol request failed. In a separate
  block, clearer wording prevented the same error and saved 4.25% over
  the old wording. Both arms passed 6/6 in each block. Mode choices varied
  between blocks. Preserve full inspection and explicit opt-in.

Python 3.14 with events passed 2,774 package tests (20 skipped).
Python 3.12 without events passed 2,773 (21 skipped). The research
selection passed 240 tests. Ruff and strict mypy passed. All 106
evidence requests replayed identically, including two rejected calls.

### Original cycle 68 plan · Combined navigation cost against RC4

- Compare RC4 with the integrated MCP schemas on fresh mixed tasks.
  Include flows, impact, structural neighbors and stop-after-miss audits.
  Measure the actual choice of mode, exact sites and repeated source reads.
- Attribute total input to schema, orientation, inspection and recovery.
  Report results per project and sensitivity to the most expensive task.
- Check time to first useful evidence, warm CPU and default tool schema
  size. Keep speculative lines and automatic fallback offline.

## Sixty-sixth cycle · Compact inspection on request

Based on `b2f84a5`. Local integration adds `mode="compact"` for exactly
two endpoints. Default inspection, path misses and orientation keep their
wire formats. The option skips structural neighbors and keeps source
verification, relation evidence and omission reporting.

- [Core replay](benchmarks/TRIAL66.md#engine-replay) saved 32.57% of reply
  tokens and 27.25% of CPU across 6,849 pairs. No visible source or site
  coordinates were lost. The ordinary reply digest matched cycle 59.
- [Six agent routes](benchmarks/TRIAL66.md#agent-comparison-after-a-miss)
  passed 6/6 in both full and compact arms. Compact used 17.07% fewer
  visible tokens and 20 calls instead of 23. Adding a line cost 4.11%
  more than compact and one explanation missed a required method name.
- [Independent Roslyn check](benchmarks/TRIAL66.md#independent-candidate-check)
  found 26 strict leads in 2,432 misses. All were on known routes but
  covered only seven unique locations. Keep the line filter offline.
- [Qualified orientation](benchmarks/TRIAL66.md#orientation-against-the-default)
  saved 11.82% against default over nine flows. Both arms passed 9/9.
  Median core CPU rose 4.41%. One task accounted for 70% of the savings.

Python 3.14 with events passed 2,770 package tests (20 skipped).
Python 3.12 without events passed 2,769 (21 skipped). The research
selection passed 238 tests. Ruff and strict mypy passed. All 105
evidence requests replayed exactly.

### Original cycle 67 plan · Broader adoption checks

- Replay voluntary compact selection using the integrated tool description.
  Include questions that need structural neighbors, where full inspection
  may be cheaper overall. Track recovery calls and exact locations.
- Test qualified orientation on new projects and unambiguous tasks.
  Measure the common case without same-file collisions and the cost of
  schema instructions. Check whether packing can skip extra serialization.
- Keep automatic path fallback and candidate lines out of the default.
  Revisit hints if independent cases show fewer follow-ups.

## Sixty-fifth cycle · When to include evidence

Based on `d1652bd`. Research only. The installed tools are unchanged.

- [Optional inspection](benchmarks/TRIAL65.md#choice-after-a-miss) saved
  36.05% of visible tokens. Both arms passed 6/6 in 16 calls. Agents
  chose compact evidence for all four routes and stopped at both search
  audits. Manual reads rose from three to four. One hint pointed to the
  wrong Dapper overload. Keep the initial miss small.
- [Candidate lines](benchmarks/TRIAL65.md#audit-of-candidate-lines) were
  checked against compiler routes. A stricter rule suppressed all 103
  outside lines but kept just 110 of 191 useful new lines. It returned
  only two suggestions on 593 additional misses. Keep it experimental.
- [Qualified orientation](benchmarks/TRIAL65.md#qualified-orientation-on-new-projects)
  saved 6.86% against compact rows across six new projects. First inspections
  included both targets on 5/6 → 6/6 tasks. Both arms passed 6/6. Packing
  with existing search candidates preserved all 6,180 pages after decoding
  and added 3.53% median CPU in three paired passes.

All 58 evidence calls replayed exactly. The Python 3.14 research selection
passed 236 tests. Ruff and strict mypy passed. See [token savings](TOKEN_SAVINGS.md)
for the measurement scope.

### Original cycle 66 plan · Compact inspection on request

- Try explicit compact endpoint inspection in the existing inspect tool.
  Preserve ordinary full inspection, small path misses and an easy way
  to recover detail. Compare calls, manual reads and exact locations.
- Measure the contribution of the candidate line separately. Freeze the
  filter before testing new overloads and independent compiler routes.
- Compare qualified rows directly with default orientation on a broader
  mix of lookups and flows. Check CPU and total task cost together.

## Sixty-fourth cycle · After a path miss and before symbol loading

Based on `9a30cf0`. The engine change is local. MCP formats remain unchanged.

- [Deferred endpoint reads](engine/ENDPOINTS64.md) loaded 67,498 symbol
  definitions instead of 83,453 (−19.12%). Inspection CPU fell 1.03%
  across four paired passes. All 8,913 batch and focused replies matched.
- [Marked compact fallback](benchmarks/TRIAL64.md#after-a-path-miss) saved
  41.88% of visible tokens on three tasks. Full and marked scored 3/3.
  Compact alone repeated the FastMember line 63 error. Of 1,067 proposed
  lines, 103 were outside the known compiler routes. Automatic fallback
  needs to replace 64.55% of full inspection token volume to break even.
- [Qualified rows](benchmarks/TRIAL64.md#choosing-an-implementation) saved
  24.19% on four ambiguous tasks. Both first-choice targets appeared in
  4/4 inspections, up from 3/4. All locations passed, but the judge
  rejected one incomplete explanation. Reuse names from search candidates.
- [Token savings](TOKEN_SAVINGS.md) separates the two changes and baselines.

Python 3.14 with events passed 2,767 package tests (20 skipped).
Python 3.12 without events passed 2,766 (21 skipped). The research
selection passed 234 tests. Ruff and strict mypy passed.

### Original cycle 65 plan · When to include evidence

- Give agents a real choice to stop after a miss, ask for compact
  evidence or recover full detail. Include tasks where a path miss
  suffices. Measure displaced token volume and total calls per task.
- Diagnose the 103 unmatched hints. Test alternative implementations,
  stale files and name collisions before showing a candidate by default.
- Repeat qualified orientation on new projects with a separate check
  for correct implementation choice and completeness of the explanation.
  Profile packing from existing candidates inside the normal budget.

## Sixty-third cycle · Cross-file choices and grouping cost

Based on `05a4b94`. Only inspection grouping changed in the package.

- [Engine](engine/RELATIONS63.md) reused the existing evidence order.
  Median paired inspection CPU fell 1.20% over four passes. All 6,849
  batch and 2,064 focused single replies matched byte for byte.
  Delaying full relation objects showed no consistent gain.
- [Blinded navigation](benchmarks/TRIAL63.md) scored 6/6 on each arm.
  Shared fields saved 19.69% on the initial mixed name/path evidence.
  Two extra requests on Rust method selection drove visible exchange
  cost up 11.71%. Inspection-only line numbers cost 3.23% more.
  Keep both projections experimental.
- [Token savings](TOKEN_SAVINGS.md) now records both outcomes. Adding
  qualified names for same-file collisions offline still saved 14.44%
  across 6,135 name probes. Ordering, coverage and file matches survived.

Python 3.14 with events passed 2,766 package tests (20 skipped).
Python 3.12 without events passed 2,765 (21 skipped). The research
selection passed 230 tests, plus a separate qualification regression.
Ruff and strict mypy passed.

### Original cycle 64 plan · Distinguishing implementations

Compare compact rows with and without qualified names on ambiguous
cross-file flows. Score first-choice handle accuracy, retries, full
exchange cost and joint answers. Measure the cost of obtaining qualifiers
during search. Profile endpoint symbol loading before grouping.

#### Compact inspection after a path miss

Revisit [FastMember in cycle 61](benchmarks/TRIAL61.md#interactive-diagnostic)
and at least two fresh cross-file cases. In FastMember both solvers read
TypeAccessor.cs manually. Neither initial endpoint window (ObjectAccessor.cs
52–58 and TypeAccessor.cs 85–88) showed line 64. The compact arm cited
blank line 63 for CreateNew. Its behavior answer passed. The [cycle 62
recheck](benchmarks/TRIAL62.md#line-labels) also saw a miscount on a manual
read. Inspecting the intermediate TypeAccessor.Create showed lines 51–69
and the invocation at 64. The stored binding was ambiguous, low confidence.

- Compare full and compact fallbacks with both endpoint windows and
  one-hop sites. Then isolate a single change to compact output. Put the
  absolute line number beside a verified call expression, including a
  bounded intermediate excerpt when the site lies outside the windows.
  Use only runtime evidence, validate source freshness, preserve resolution
  and confidence, and leave the path miss explicit. A verified line
  does not establish a unique target. Omit the hint on stale source.
- Include both visible and out-of-window calls, ambiguous targets and a
  stale-source control. Keep manual reads identical. Score location slips,
  wrong targets, unsupported paths and behavioral errors separately.
  Count retries, full-response requests and total visible tokens. Keep
  orient fixed across these arms.
- If the citation error does not recur, quality holds and the savings
  survive recovery requests, make compact evidence the default only in
  the path-miss response. Keep ordinary inspection available for the full
  view. Avoid implicit session state or changes to successful paths.

## Sixty-second cycle · Compact orientation and exact line citations

Local work based on `60d2ebf`. The runtime reuses validated enum values
when reading relations. Navigation formats remain experimental.

- **[Engine](engine/RELATIONS62.md).** Caching the small set of valid enum
  strings saved 12.95% of row conversion CPU on high-degree reads and
  0.81% of complete inspection CPU in four paired passes. All 198,559
  ordered relations and 6,849 replies matched. Wall-time changes were
  inconclusive. Of 188,780 reference sites, 65,560 disappeared during
  group selection and 7,133 during subsequent projection.
- **[New A/B protocol](benchmarks/CODEX_AB.md).** Use isolated Codex
  sessions with GPT-6.2 Sol High for both arms and a separate GPT-6.1
  Terra xhigh judge. No Claude login required. The first run collected
  64 answers in two paired blocks, replayed 167 requests and scored
  behavior blind, with independent checks of exact locations.
- **[Orientation](navigation/ORIENT62.md).** One ordinary search with
  shared row fields saved 16.93% of reply tokens on 6,135 probes at
  1.25% extra CPU. All probes and 45 controls reconstructed exactly.
  [Agent lookup tasks](benchmarks/TRIAL62.md) used 8.69% fewer visible
  exchange tokens and two fewer calls, scoring 14/16 in each arm.
- **[Line numbers](benchmarks/TRIAL62.md#line-labels).** Exact route
  locations rose from 12/16 to 16/16 at 2.69% more visible tokens.
  All four plain misses involved manual reads. Numbering both kinds of
  source window leaves the effect of inspect alone unresolved.

Python 3.14 with events passed 2,765 package tests (20 skipped).
Python 3.12 without events passed 2,764 (21 skipped). The research
selection passed 228 tests. Ruff and strict mypy passed.

### Cycle 63 candidate · Applying the results

Test compact orientation with the actual MCP instructions, final
budget estimate and mixed name/path queries on multi-file flows.
Keep file-only matches, ordering and coverage. Compare numbered
inspection windows with the same manual reads in both arms. Select
questions whose decisive lines appear in the inspection window.
Profile delaying relation object construction until group selection,
preserving ranking, test diversity, omitted counts and site ordering.
Require identical full replies before adopting an engine change.

## Sixty-first cycle · Relation reads and independent navigation tasks

Based on published `v0.8.0rc4` (`e39c742`). Only the shared relation
reader changed in the package. No schema, index, tool or instruction
changes.

- **[Engine](engine/RELATIONS61.md).** Reading optional fields directly
  avoided five lists of column names per row. All 198,559 ordered
  relations and 6,849 wire replies matched. Median paired inspection
  CPU fell 1.56% over four passes. Elapsed and p95 changes were within
  run-to-run variation. Keep the existing batched SQL.
- **[Follow-ups](benchmarks/TRIAL61.md).** Eight projects outside the
  previous agent trial, 32 answers, 90 replies. After a path miss the
  smaller projection retained both sources and saved 29.25% of reply
  tokens. Manual reads rose from seven to eleven. One call line was
  wrong. Exact lookup saved 24.31% on four ambiguous names and 1.21%
  on four imprecise names. Each lookup arm passed both checks on seven
  of eight questions. These are exploratory Terra results.
- **[Name collisions](benchmarks/TRIAL61.md#mechanical-control-for-names).**
  Even a complete exact page can hide the intended symbol when the
  supplied prefix names a different declaration. Requiring every normal
  ranked and weak handle to remain present kept all previously visible
  targets across 6,135 probes. On 2,045 whole names it exposed 12 more
  targets and saved 11.53% of first-reply tokens. Computing two pages
  can cost more CPU and the check does not protect file evidence.

Python 3.14 with events passed 2,762 package tests (20 skipped).
Python 3.12 without events passed 2,761 (21 skipped). The research
selection passed 218 tests before the final policy check was added.
All six follow-up tests including that check passed on both versions.
Ruff and strict mypy passed.

## Sixtieth cycle · Inspection speed and follow-up costs

Local work based on `b28e384`. Only the verified source reader changed
in the package. No new SQLite index, writer contract or wire format.

- **[Engine](engine/SELECT60.md).** Read and hash the full file as before.
  Decode and normalize only the requested lines. All 6,849 two-endpoint
  inspections matched cycle 59 byte for byte. Across four paired passes
  elapsed time fell 15.21%, CPU 15.30% and p95 17.91%. The selection
  profile still showed 9,394 SQL calls for 685 inspections.
- **[Agent follow-ups](benchmarks/TRIAL60.md).** On six path questions,
  removing surrounding declarations while retaining both sources and
  one-hop sites saved 20.96% of reply tokens including follow-ups. Both
  this arm and the current tool passed both checks on four questions.
  Omitting destination source saved just 14 more tokens overall and
  passed six. Exact-name orientation saved 35.17% on six separate tasks.
  Keep all projections offline pending larger trials.
- **[Go graph](navigation/RECEIVERS58.md).** A new compiler control
  showed a wrong target when an optional method hides a promoted one.
  Excluding conditional declarations preserved all 18 extra verified
  paths in chi across 1,164 tasks in three projects. Still offline.

### Cumulative check against v0.8.0rc3

Use the [paired procedure](engine/PROFILE58.md#reproduce) with
`git archive v0.8.0rc3 src` for the baseline and `0e3547f` for the
candidate. Replay 44 orientations and 118 inspections per process on
174 Synapse files and 520 VS Code files on a shared Apple M4 with
Python 3.14.4. Six warm pairs in AB, BA, BA, AB, AB, BA order produced
the same ordered reply digest in all twelve processes,
`398d7b1e0414f163357cb776d8c07f72636cc9e83fa7e6a94fafd2df4a485084`.

| Per replay | RC3 median | Candidate median | Median paired change |
| --- | ---: | ---: | ---: |
| Handler elapsed | 1,360.9 ms | 711.9 ms | −50.77% |
| Process CPU | 1,321.4 ms | 682.3 ms | −50.90% |
| Orientation elapsed | 1,069.6 ms | 425.8 ms | −62.58% |

Elapsed savings ranged from 34.44% to 59.64% across pairs. This measures
warm handlers across cycles, excluding indexing, transport and model time.
The 6,849-call core replay uses different inputs and a different baseline.

### Release recommendation and next step

Limit a proposed 0.8.0rc4 to batched scoped counts, redundant search
elimination, consistent pages and totals during concurrent writes,
incremental class peer sizing and verified source windows. Keep the
existing two-tool contract. The local wheel still carries RC3 metadata.
A clean installation passed CLI and adapter dry runs, verified 68 grammars
and indexed 101 files with 2,885 symbols. No release or host update.

Python 3.14 with events passed 2,762 package tests (20 skipped).
Python 3.12 without events passed 2,761 (21 skipped). The research
selection passed 216 tests. Ruff and strict mypy passed. These checks
ran on macOS only.

## Fifty-ninth cycle · Inspection after unsuccessful path queries

Local work based on `38ab594`. Production changes only affect the cost
of adding class methods. No change to tool behavior or persistence.

- **[Engine](engine/INSPECT59.md).** Size class peer additions incrementally
  and check the final wire string. All 6,849 fallback replies matched
  byte for byte. Paired elapsed time fell 10.55%, CPU 10.99% and p95
  12.17% in core inspection. Only C# exercised this optimization in
  the replay. Evidence selection took 61% of sampled profile time.
- **[Context](navigation/FALLBACK59.md).** Preserve both source windows
  and all returned one-hop sites, dropping nearby declaration lists and
  extra metadata only after a path miss. Each original fallback was
  smaller. Total replay cost fell 18.12%, or 29.23% with exact-name
  orientation and a file retry. Omitting destination source raised
  that combined saving to 33.50%. Measure extra reads before choosing.
- **[Weak sites](navigation/CONTROLS59.md).** A site alone lost complete
  route line coverage on 421 questions. A hint alongside both directions
  added 119 sets of lines. On 315,044 alternative destinations there
  were 79 single-declaration leads. A compiled C# counterexample defeated
  the strictest filter. Keep weak-site excerpts offline.
- **Reading check.** Two isolated reviewers each selected a correct first
  call line on all twelve cases. One projected response led to a claim
  stronger than the indexed proof. The reviewers requested extra source
  in 23 of 24 decisions. This was a small packet exercise with no tools
  for follow-up. It did not test the preferred no-hint arm.

Python 3.14 with events passed 2,761 package tests (20 skipped).
Python 3.12 without events passed 2,760 (21 skipped). The research
selection passed 210 tests. Ruff and strict mypy passed.

## Fifty-eighth cycle · Orientation retries, grouped counts and typed calls

Based on `353c166`. Production changes cover SQLite reads and orientation.
The MCP wire format, instructions, schema and writer contract are unchanged.

- **[Engine](engine/PROFILE58.md).** Combine 239 count queries into 44
  scoped scans. Across 162 warm requests, paired orientation elapsed time
  fell 19.95%, total handler time 12.04% and CPU 13.24%. Replies matched
  byte for byte. Continue profiling readiness and projection costs.
- **[Orientation](navigation/ORIENT58.md).** On 13,033 compiler tasks,
  dropping retries lost 141 verified paths. An offline exact-name page
  with file-specific retries cut retries from 3,469 to 1,870 and total
  reply tokens by 9.44%. Supplying both file paths initially saved
  23.99%. Both recovered 39 extra verified paths. Test realistic file
  discovery, overload selection and follow-up costs blind before shipping.
- **[C#](navigation/CS58.md).** Roslyn confirmed 130 proposed sites.
  Reproduced 99 Dapper gains with stricter partial-class checks and
  recovered another 585 Scriban paths. Require independent projects,
  assembly identity and ambiguity controls before generalizing.
- **[Rust and Go](navigation/RECEIVERS58.md).** Recovered 260 Rust
  and 18 Go paths offline. A compiled Rust trait counterexample and
  50 missing labels block promotion. Validate Go on additional projects.
- **[Git review](navigation/DIFF58.md).** Cap ordinary donor copies
  and stop when the source changes. During WAL churn cumulative logical
  staging fell 59%. Ordinary copies still verified 0/24, so prefer a
  fresh build under contention. Verify on a non-cloning filesystem.

Each graph experiment uses the original client. Do not combine these
numbers with orientation savings. The package suites passed on Python
3.14 with events (2,760 passed, 20 skipped) and 3.12 without events
(2,759 passed, 21 skipped). After switching the aggregate syntax,
604 index, navigation and MCP tests passed again on each interpreter.
The research suite passed 203 tests plus two separate C# tests.
Ruff and strict mypy passed.

## Fifty-seventh cycle · Faster search and missing call evidence

Local branch `feat/cycle57` from `4a0747a`. Only search and orientation
changed in the package. The MCP and persistence contracts are unchanged.

- **[Engine](engine/ORIENT57.md).** Count each distinct term once and
  avoid full fallback scans after finding every match. Paired warm wall
  time fell 46.9% and CPU 46.4% on 162 recorded calls with identical
  replies. Search pagination stays consistent across a concurrent write.
  All 13,033 compiler replay records matched the baseline.
- **[Graph](navigation/GAPS57.md).** Ranked 884 missing pairs behind
  3,198 one-gap questions. Six Roslyn-confirmed Dapper sites recovered
  99 verified answers offline. Test partial owners against shadowing,
  multiline receivers and unrelated assemblies before changing resolution.
  Next investigate Scriban overloads with the compiler oracle.
- **[Context](navigation/CONTEXT57.md).** A known qualified name restored
  652/1,380 hidden starts, a compact first page 367. All 550 weak sites
  had readable excerpts. Test false claims and actual inspection savings
  before returning these to agents.
- **[Git review](navigation/DIFF57.md).** A private donor let the first
  writer proceed during a stalled backup. Two first reviews took about
  one third of fresh-build time. Measure checkpoint churn, physical
  copy cost and Windows cleanup next.
- **[Agent trial](benchmarks/TRIAL57.md).** Expanded the historical
  comparison to eight tasks across five languages and four arms.
  All 15 engine/language probes passed. Live blind scoring remains open.

Python 3.14 with events passed 2,756 package tests (20 skipped).
Python 3.12 without events passed 2,755 (21 skipped). The research
selection passed 193 tests, followed by a five-test context rerun
including a new overload-page test. Ruff and strict mypy passed.

## Fifty-sixth cycle · Failed paths, warm requests and review isolation

Research branch based on v0.8.0rc3 (`7f230a3`). No changes to the
package, writer contract, MCP profiles or stable release line.

- **[A · Failed questions](navigation/MISSES56.md).** Replayed all
  13,033 pairs exactly. Of 8,260 unsuccessful tasks, 19 lacked an
  endpoint, 1,380 lost a handle, 6,845 lacked an indexed route, four
  required more than five hops and 12 returned unverified routes.
  The fixed fallback consumed 14.11 million tokens. More traversal
  breadth alone would recover none of these tasks.
- **[B · Partial evidence](navigation/MISSES56.md#name-only-leads).**
  540/550 leads with one indexed declaration matched all compiler
  hops. Ten did not, and four random controls triggered. Keep these
  out of trusted paths. Blind-test a site excerpt without a target
  claim before replacing an ordinary inspection.
- **[C · Engine](engine/PROFILE56.md).** Reusing 195 repeated counts
  per 162 recorded calls preserved every reply. Median paired CPU
  fell 16.8% in the prototype. Next reuse the exact count inside one
  orientation snapshot and verify independent pagination. Unresolved
  name lookup took 0.39% of profiled handler time.
- **[D · Git review](navigation/DIFF56.md).** The research worker
  skips rollback-journal donors and the parent cleans up after a
  killed worker. Host opening succeeded in 3 ms instead of timing
  out. Quiet first review rose from 684 to 3,480 ms on that donor.
  Test atomic donor replacement and Windows cleanup next.
- **[E · Agent trial](benchmarks/TRIAL56.md).** Prepared 16 cells
  across file tools, v0.7.0, RC2 and RC3. Checked local runtimes,
  workspace drift and blinded score joining. Failed sessions retain
  zero credit. No live solver or judge was run. Broaden the task set
  beyond the one Python slice before generalizing.

Python 3.14 passed 2,753 package tests with 20 skips and 94% coverage.
The navigation and benchmark selections passed 183 distinct tests
including the final benchmark rerun. Ruff and strict mypy passed.

## Fifty-fifth cycle · Verified call paths and the RC3 rehearsal

- **[C#](engine/CS55.md).** Nested classes and typed property arguments
  added 17 Roslyn-confirmed cross-file calls. Strict invocation matches
  reached 2,475/4,646. Limit the new argument checks to partial classes
  to preserve ordinary class behavior around preprocessor directives.
- **[Go](engine/GO55.md).** Ranges over direct slice-returning methods
  raised matches to 1,217/1,308 (+9). All 1,682 controls stayed clean.
- **[Rust](engine/RUST55.md).** Concrete by-value field calls recovered
  two memchr sites, reaching 319/2,502. Borrowed and generic dispatch
  still need stronger evidence.
- **[Navigation cost](navigation/FLOWS55.md).** Of 13,033 questions,
  4,773 now have verified answers (+551). All prior successes survived.
  The client used 551 fewer calls and 1,130,116 fewer response tokens.
  After RC3, test Dapper generic calls with ref arguments, Chi variadic
  function results and hashbrown field ownership.
- **[Cold builds](engine/COLD55.md).** The comparison driver can verify
  and discard a warmup pair and report paired CPU and wall changes.
  The local CPU median fell 5.6% but individual pairs changed sign.
  Repeat on a dedicated host before claiming an improvement.
- **[Git review](navigation/DIFF55.md).** A committed edit during a
  full WAL backup followed by cancellation or resumption produced no
  stale answer. Measure the first writer switching to WAL during a
  long backup. Keep the experiment outside the default profile.
- **[RC3 rehearsal](engine/RC55.md).** Freeze graph changes for RC3.
  The wheel, CLI and isolated RC2 upgrade passed locally. No release
  was published. Writer 43 and extractor 29 require one rebuild
  under schema 8.

All 36 edit states on eight projects matched clean builds. Python
3.14 with events passed 2,753 tests with 20 skips. Python 3.12
without events passed 2,752 with 21 skips. Both reported 94%
coverage. All 223 selected research tests, Ruff and strict mypy passed.

## Fifty-fourth cycle · Compiler paths, Rust import pruning and SQLite overlap

- **[C#](engine/CS54.md).** Static overload pairs and constrained
  extensions reached 2,458/4,646. A direct caller check keeps an
  unverified MediatR lambda out of a returned path. Test lexical
  lookup from nested types into an enclosing partial class next.
- **[Navigation cost](navigation/FLOWS54.md).** Of 13,033 questions,
  4,222 now have a verified answer (+161). All previous answers
  survived. The client used 186 fewer calls and 356,272 fewer reply
  tokens. Temporary graph experiments suggest 196 potential pairs
  for two Dapper GridReader calls to `GetCacheInfo`, and 49 for two
  Scriban `LogError` sites. Recheck with the actual bounded client.
- **[Rust](engine/RUST54.md).** Public associated functions added
  22 cross-file hits, reaching 317/2,502. Verified paths rose from
  12 to 19 of 2,446. A typed field can select a trait method before
  an inherent method. Test concrete by-value receivers first.
- **[Go](engine/GO54.md).** Simple type assertions promoted 24
  existing hints, reaching 1,208/1,308 and 420/457 across files.
  Investigate local range variables over direct slice-returning methods.
- **[Cold builds](engine/COLD54.md).** Rejecting impossible Rust
  import prefixes removed 39,690 attribute checks on Tokio and
  22,240 on Clap. Isolated graphs matched while path dependencies
  shrank. Compare full builds under stable CPU conditions.
- **[Git review](navigation/DIFF54.md).** A real watcher commit
  between stamp and read forced a clean build. During a pinned
  transaction the old snapshot verified and reconciled. The session
  rejected checkout drift in both cases. Repeat with full backups
  and cancellation under contention.

Writer 42 and extractor 28 require one rebuild under schema 8. All
36 edit states on eight projects matched clean builds. Python 3.14
passed 2,744 tests with 20 skips. Python 3.12 passed 1,918 selected
tests with one skip. The research selection passed 210 tests. Ruff
and strict mypy passed.

## Fifty-third cycle · Direct fields, compiler paths and concurrent reviews

- **[Go](engine/GO53.md).** One named field step links 24 more sites,
  reaching 1,184/1,308 and 419/457 across files. The client verified
  151/189 Chi paths, up from 39. Test local type assertions such as
  `c := in.(*Command)` on Cobra's 23 missed sites.
- **[Rust](engine/RUST53.md).** Named struct calls raised compiler
  matches to 295/2,502. Split inherent blocks and module aliases
  passed two feature builds. Only 12/2,446 cross-file flow questions
  succeeded. Prioritize imported constructors and typed field receivers.
- **[C#](engine/CS53.md).** Twelve more Scriban character extensions
  matched Roslyn, reaching 2,449/4,646. Test overload elimination with
  Dapper's `CreateParamInfoGenerator` and private extension visibility
  across partial declarations.
- **[Navigation cost](navigation/FLOWS53.md).** The client now runs
  13,033 compiler questions across three languages. Go gained 112
  paths while reply tokens fell 10.6%. Rank individual missing edges
  by potential paths before implementing new rules. The leading
  Dapper candidate could connect 94 more pairs. Keep lambda owners
  and construction sites separate when scoring evidence.
- **[Concurrent Git review](navigation/DIFF53.md).** All six reviews
  during active edits rejected drift. All six quiet sessions returned
  identical cached pages. Instrument actual donor reuse and SQLite
  transaction overlap next. Keep Windows cleanup on the backlog.
- **[Cold builds](engine/COLD53.md).** Four larger repositories retained
  file and symbol counts. The largest database increase was 256 KiB.
  Tokio CPU medians changed direction on repeat (−4.1% to +7.8%).
  Prioritize isolated runs for Tokio and Clap.

Writer 41 and extractor 27 rebuild older indexes once under schema 8.
All 36 edit states on eight projects matched clean builds. Python 3.14
passed 2,719 tests with 20 skips. The Python 3.12 selection passed 1,893
with one skip. Ruff and strict mypy passed.

## Fifty-second cycle · Method calls, navigation cost and Git review cancellation

- **[Go](engine/GO52.md).** Calls on a method result recovered 18 Cobra
  sites. Compiler matches reached 1,160/1,308 overall and 412/457 across
  files. Next verify direct struct fields with pointer, embedded field,
  shadowing and type edit controls.
- **[Navigation cost](navigation/FLOWS52.md).** The fixed Go client
  verified 979/1,164 paths, up from 973, with six fewer calls and
  9,927 fewer reply tokens. Adding one missing Chi call through
  `mx.tree` to a temporary graph connected 101 of its 150 unresolved
  pairs. Test this first and replay the actual bounded search. Extend
  the client to Rust and C# before drawing broader conclusions.
- **[Rust](engine/RUST52.md).** After checking declaration prefixes,
  compiler matches rose from 120 to 263 of 2,502. Gains include 125
  calls within an inherent implementation and 18 cross-file functions,
  three via public exports. Check split implementations and module
  aliases across more feature sets next.
- **[C#](engine/CS52.md).** Twelve new Scriban calls on scalar receivers
  raised strict matches to 2,437/4,646. Investigate indexed receivers
  such as `text[i].HexToInt()` across partial declarations.
- **[Cold builds](engine/COLD52.md).** Reusing qualified names lowered
  median Dapper CPU by 3.7% in isolation. Integrated medians fell on
  all three inputs, with overlapping ranges. Repeat on larger projects
  including Rust.
- **[Git review](navigation/DIFF52.md).** The experimental POSIX server
  isolates cancellable builds in a worker. Tests verified live watcher
  reuse between edits, stale rejection, cancellation and timeout. Next
  measure concurrent writes, process startup and Windows cleanup.

Writer 40 rebuilds older indexes once. All 36 edit states across eight
projects matched clean builds. Python 3.14 passed 2,693 tests with 20
skips and 94% coverage. The research selection passed 199 tests and the
Python 3.12 compatibility selection passed 1,867 with one skip. Ruff and
strict mypy passed.

## Fifty-first cycle · File modules, receiver types and private Git review

- **[Rust module paths](engine/RUST51.md).** Rustc confirms 120/2,502
  calls after prefix checks, including 54/1,088 across files. All
  additions are free functions. Next test explicit re-exports across
  feature configurations and measure root-module edit costs.
- **[Nested Rust functions](engine/RUST51.md#what-changed).** Four
  mismatched neutral caller hints now point at the nested owner.
  Eight same-file hints became ambiguous. Track both coverage and
  incorrect external hints before considering method dispatch.
- **[Go](engine/GO51.md).** Recovered 165 calls on pflag's CommandLine
  for 1,142/1,308 overall and 401/457 across files. Next audit chained
  calls after Cobra Root and Parent with return-type edits.
- **[C#](engine/CS51.md).** Imported extensions and foreach element
  types add 22 strict cross-file hits, reaching 2,425/4,646. Test
  primitive receivers and competing imports next.
- **[Cold builds](engine/COLD51.md).** The extra Go work is visible on
  Cobra against RC2. Direct identifier checks reduce isolated binding
  time, but the integrated cold measurements remain noisy and all
  three medians rose. Repeat adjacent trials under stable load.
- **[Git review](navigation/DIFF51.md).** A verified donor lowered
  median first request time from 4,619 to 827 ms on six pinned reviews.
  Revalidating a cached page took 144 ms versus 428 ms to recompute.
  Next exercise a live donor, cancellation and Windows cleanup.
  Keep the tool outside the default and full profiles.

The combined writer 39 replay matched all 36 incremental states
against clean builds on eight projects. The compiler joins reproduced
the Go and C# counts above. Rust JSONL matched the isolated branch
byte for byte across all twelve crates. The full Python 3.14 suite
passed 2,663 tests (20 skipped, 93% coverage), the Python 3.12
core and MCP selection passed 1,837 (one skipped), and 192 research
checks passed. The storage layout remains at schema 8.

## Fiftieth cycle · Compiler evidence, Git review and RC2 comparison

- **[Go](engine/GO50.md).** Typed parameters and locals recover 68
  calls, reaching 977/1,308. All 49 new cross-file hits come from
  Cobra. No trusted mismatches or extra rows. Next test package
  variables initialized by factories against pflag's 165 misses.
- **[C# calls](engine/CS50.md).** Recover 33 reduced extensions and 33
  local functions, reaching 2,403/4,646 strict invocations. All 2,411
  targets match, with eight differences in caller starts. Test imported
  extensions and conditional attributes next.
- **[C# construction and interfaces](engine/CS50.md#which-evidence-changed).**
  Constructor hits rose from 2 to 226/916. Generic interface arity
  passed compiled controls but five real cases still lack receiver
  types. Check loop element types before external service factories.
- **[Rust](engine/RUST50.md).** Twelve crates yield 16 raw and 66
  prefix-verified matches out of 2,502. No trusted cross-file hits out
  of 1,088. Investigate explicit module paths, competing imports,
  conditional files and nested function ownership. Keep unique-name
  hints neutral given 303 incorrect external bindings.
- **[Git review](navigation/DIFF50.md).** An isolated research server
  serves pinned POSIX checkouts over stdio. The smaller projection
  retains 37/37 declarations, 416/416 changed lines and 19/22 strict
  paths. Next bound startup, measure repeated real reviews and verify
  Windows cleanup before considering product integration.
- **[RC2 comparison](engine/RC50.md).** Across six projects, median
  worker wall time fell from 210 to 68 ms and CPU from 205 to 65 ms.
  The paired navigation sample cost 0.26% more tokens. Cold medians
  rose on three projects. Profile Go and C# cold resolution and repeat
  with more adjacent samples before drawing a general speed conclusion.

## Forty-ninth cycle · Compiler checks and language boundaries

- **[Go receiver calls](engine/GO49.md).** Writer 37 recovered 909/1,308
  compiler-confirmed calls, up from 379. Cross-file hits rose from 116
  to 280 of 457. No wrong targets or extra predictions appeared. Next
  measure selectors on typed parameters and locals with lexical vetoes.
- **[Roslyn](engine/ROSLYN49.md).** On four libraries, 2,337/4,646
  invocations matched both endpoints. Seven trusted rows differed in
  caller start under conditional attributes. Reject the false Dapper
  property target on construction. Next prioritize extension methods
  (0/237), generic interface dispatch and conditional evidence.
- **[Mixed workspaces](engine/MIXED49.md).** Sharing a root changed
  7,410/97,722 resolutions on five independent language inputs. Language
  groups eliminated all differences on this corpus. Check related
  languages in real shared projects and same-language project boundaries.
- **[Watcher](engine/MIXED49.md#crowded-names-and-import-changes).**
  Renaming a common method now revisits 64 files instead of 128 on a
  mixed fixture. All 64 Python re-export targets switch correctly. Next
  measure broader mixed batches and real import traces.
- **[Git review](navigation/DIFF49.md).** Peak Python RSS fell from
  903 to 93 MiB on the four-byte line fixture. Six reviews retained
  37/37 declarations and 19/22 strict paths. Keep the runner offline.
  Check deep repeated source requests and Windows process cleanup
  before considering an MCP request.

## Forty-eighth cycle · Resolution inputs and compiler evidence

- **[Incremental dependencies](engine/DEPENDENCIES48.md).** Writer 36
  tracks indirect lookups including misses. Dapper and pytest now parse
  zero dependents for unrelated additions and seven and one respectively
  for method renames. All 36 states matched clean builds. Eight databases
  grew by 320 KiB combined. Next measure crowded names, import changes
  and ordinary editor traces. Investigate cross-language type competition.
- **[Go graph accuracy](engine/GRAPH48.md).** All 379 trusted calls
  matched the compiler, covering 379/1,308 eligible sites and 116/457
  across files. The receiver probe found another 530 correct targets
  but failed a shadowing control. Prioritize lexical guards and build
  selection before promoting method calls. Extend independent checks to
  another language.
- **[Native watcher](engine/PARSER48.md).** Two cached trees hit 7/72
  direct parses from Synapse history and 11/16 on a VS Code locality
  control. All 88 extractions matched. Keep reuse offline pending editor
  traces, stable timing, a shared memory bound and generation checks.
- **[C# directives](engine/PARSER48.md#c-conditional-argument).** The
  minimized grammar error blocks reuse in Dapper but both constant
  variants preserve the indexed graph. Inactive conditional calls can
  still appear. Retest the reproducer on grammar updates and distinguish
  conditional evidence before using it as build-specific proof.
- **[Git review](navigation/DIFF48.md).** Batch hunks in one comparison.
  Git commands dropped from 48 to 17 for 32 files. All ten sustained
  edit trials rejected the changing checkout. Recovery remains at 37/37
  declarations and 19/22 strict paths. Measure peak memory on large
  patches and portable subprocess limits before MCP integration.

## Forty-seventh cycle · Watch costs and evidence across languages

- **[File metadata and dependencies](engine/MAP47.md).** Read file rows
  on demand within small watch transactions. Across 32 paired VS Code
  edits, median process CPU fell from 502 to 458 ms and wall time from
  560 to 539 ms. Dapper and pytest still reparse 87 and 37 dependents
  on declaration changes. A narrower invalidation rule lost a Python
  receiver dependency. Writer 35 fixes a related stale edge in both
  incremental writers. Track receiver dependencies before narrowing.
- **[Tree reuse](engine/PARSER47.md).** All 576 extraction comparisons
  agreed. Repeating edits to one VS Code file saved a median 46 ms of
  parser CPU per pair. Alternating files lost every hit. Measure locality
  and memory in the daemon and isolate Dapper's preprocessor fallback
  before enabling reuse.
- **[Graph coverage](engine/GRAPH47.md).** All 8,494 reachable pairs
  in eight projects returned shortest paths across four index states.
  No real caller exceeded the scan cap. Retain the synthetic double-cap
  failure and look for real examples before adding another index.
- **[Git review](navigation/DIFF47.md).** Bind file continuation to
  checkout observations and batch historical blobs. On 32 modules,
  Git commands fell from 105 to 48. A four-file review slowed down.
  The six reviews retained 37/37 declarations and 19/22 strict paths.
  Keep review offline pending batched hunks, sustained edit checks and
  portability work.

## Forty-sixth cycle · Stable call paths and lower edit costs

- **A · [Bounded paths](engine/GRAPH46.md).** Across five VS Code row
  orders, 888 queries returned identical replies. On the clean graph,
  two-hop recall rose from 265/296 to 296/296 and three-hop reachability
  from 293/296 to 296/296. A caller above 1,024 rows combined with a
  destination above 128 can still hide a direct call. Test this case on
  other languages and measure whether an extra endpoint index is justified.
- **B · [Relation writes](engine/RELATIONS46.md).** Keep the matching
  structural prefix and update a single changed call with a stable tail.
  Across 32 edits, relation deletes and inserts fell from 4,015 to 972
  each. Appending a structural edge still replays later references to
  preserve file order. Recheck paths through Gin and Cobra after appends.
- **C · [Git review](navigation/DIFF46.md).** All 29 negative factory
  controls abstained. The six labelled changes still have 19/22 strict
  paths, 37/37 recovered declarations and 416/416 Git lines. Bounded Git
  operations and checkout checks added a median 137 ms per pair. Keep
  review offline. Measure snapshot consistency, skipped files, repeated
  Git calls and non-POSIX behavior before exposing this through MCP.
- **D · [Watcher profile](engine/MAP46.md).** Compare only map inputs,
  reuse entrypoints on unrelated edits and avoid repeated scans while
  indexing qualified names. On 32 paired VS Code edits median wall time
  fell from 1,113 to 847 ms and process CPU from 921 to 707 ms. On eight
  other projects the new writer used less CPU in 94/128 pairs. Recheck Dapper and
  pytest by edit type. Next isolate parser costs and the per-edit workspace
  file listing. Any cached state needs a memory bound, cold parity and
  invalidation across writers.

## Forty-fifth cycle · Incremental writes and review evidence

- **A · [Git review paths](navigation/DIFF45.md).** Still 19/22 strict
  test chains. The remaining three have one name hint and two unverified
  factory leads. The targeted probe added 186 estimated reply tokens and
  nine selector tokens. One of seven negative controls produced false
  leads. Keep factories offline. Test branch selection and rebinding,
  bound Git work and validate filtered or changing checkouts before MCP.
- **B · [VS Code edits](engine/MAP45.md).** Retain matching declarations
  in order and skip FTS writes for range or signature updates. With
  reference updates, median watch wall time fell from 1,150 to 705 ms
  and CPU from 983 to 626 ms across 24 warm edits per writer. All
  508,305 symbols and 2,499,731 relations matched after restoration.
  Schema 8 and writer 34 require a one-time rebuild.
- **C · [Shifted reference sites](engine/OFFSETS45.md).** The body edit
  updated 5,079 rows in place. Membership of 11/20 capped incoming
  samples changed. Compare path recall on known chains with high fan-in
  and measure the cost of a stable cross-file order.
- **D · [Four languages](engine/MULTI45.md).** All 128 incremental states
  across four writers and eight projects matched clean builds. From
  cycle 44 to the combined writer, symbol deletes and inserts fell from
  9,292 to eight per side and relation deletes and inserts from 19,331
  to 4,015. In the paired follow-up the combined writer was faster on
  119/128 edits, with a median of 115 ms versus 158 ms. Investigate
  edits that change relation counts in Gin, Cobra and MediatR.

## Forty-fourth cycle · Incremental SQLite work and review coverage

- **A · [Git review coverage](navigation/DIFF44.md).** The original
  selection matched 317/317 Git lines with no extras. Reopening omitted
  declarations recovered 37/37 labels and 416/416 lines in six reviews.
  The mixed checkout recovered 15/15 labels and 74/74 lines. Only 19/22
  pinned test chains matched. Investigate these misses, filters and files
  outside the compact reply. The prototype remains offline.
- **B · [Full VS Code edits](engine/MAP44.md).** Share a post-write
  listing and batch sparse name lookups. With [relation reuse](engine/WRITES44.md),
  the export addition fell from 1,437 to 70 execute calls. Across four
  kinds of warm edits, median watch time fell from 875 to 727 ms.
  After restoration all 508,305 symbols and 2,499,731 relations matched
  a clean build by stable ID. Measure symbol replacement and FTS work
  on body edits next, then repeat on mixed-language workspaces.
- **C · [Ordered relation updates](engine/WRITES44.md).** Export edits
  preserved all 6,272 rows. Body edits still replaced 5,079 because of
  shifted byte offsets. Check costs and global rowid sampling effects
  before attempting more selective writes.
- **D · [Native marker cost](engine/CYCLE44.md).** Resolving the marker
  once cut the isolated warm check from about 78 to 52 microseconds.
  Independent clients found a new symbol in 4/4 and 8/8 first replies
  after dropped events. Retain locking and verify on Windows.

## Forty-third cycle · Verified exports and independent checks

- **A · [Git review accuracy](navigation/DIFF43.md).** Six real patches
  matched 35/37 production change labels, 19/22 pinned test chains and
  315/317 selected Git lines. Page-local tables recovered lost decoding
  context with 17% fewer estimated reply tokens than restarting. Keep
  offline. Investigate hunk alignment and recovery of omitted symbols.
- **B · [TypeScript export reuse](engine/MAP43.md).** On full VS Code,
  repeated edits to a caller with 107 imports cost one parse after the
  first 108. In the same-store comparison median time fell from 1.279
  to 1.145 s. Profile transaction-local sharing of indexed file lists
  and avoiding unnecessary relation rewrites next.
- **C · [Go collisions](navigation/GO43.md) and [Rust build evidence](navigation/RUST43.md).**
  Two unrelated Go name collisions dropped from 21 to 13 and 18 to 8
  parses. Measure extra SQL and sibling reads in a mixed-language tree.
  Both Rust compiler checks flagged three incorrect hints in Tokio.
  Controls exposed block-level shadowing. Keep the checks offline
  until scope and build configuration can be established.
- **D · [Multiple native clients](engine/CYCLE43.md).** The first
  responses after a lost event found the symbol in four of four
  processes versus three of four. Marker coordination added about
  43 microseconds per uncontended check. Investigate a cheaper warm
  path and verify on Windows.

## Forty-second cycle · Shared evidence and selective rechecks

- **A · [Git review paths](navigation/DIFF42.md).** Fourteen offline
  reviews used 28 calls and 22,464 estimated reply tokens, down from
  30 calls and 30,387 tokens. All 283 lines and 301 additional paths
  matched. Next validate on independently labelled changes and include
  recovery from lost context. No new MCP surface.
- **B · [Full VS Code edits](engine/MAP42.md).** No missing-module
  markers on 16,734 source files. Reusing verified prior exports kept
  export edits at two parses instead of 1,195. The opposite direction
  still costs 108 parses on an edited module with 107 dependencies.
  Test verified export reuse for these targets.
- **C · [Go packages](navigation/GO42.md) and [Rust fields](navigation/RUST42.md).**
  An unused export needs one parse instead of 108. Measure common-name
  invalidation next. Writer 33 removes two incorrect Rust hints while
  retaining all 106 compiler matches. Three conditional mismatches remain.
  Keep conditional filters offline pending build-specific evidence.
- **D · [Native watcher resumption](engine/CYCLE42.md).** Four of four
  concurrent requests found a new symbol after deliberate event loss,
  up from two. A verified one-file project resumed in 4.3 ms versus 42 ms.
  Test multiple server processes and large unchanged projects next.

## Forty-first cycle · Package calls, review batches and resumption

- **A · [Git review batches](navigation/DIFF41.md).** Fourteen offline
  reviews used 30 simulated calls instead of 53 and 30,387 estimated
  reply tokens instead of 33,586. All 283 selected lines matched. Next
  resume indirect paths without repeating sites or changed source.
- **B · [TypeScript import evidence](engine/MAP41.md).** Recording
  verified missing imports reduced the VS Code subset from 76 parses
  to two. Check the full repository and modules with many own imports.
- **C · [Go packages](navigation/GO41.md) and [Rust wrappers](navigation/RUST41.md).**
  Writer 32 resolves 521 compiler-checked calls across indexed production
  Go files. Hash checks and stored bindings limit body edits to one parse
  on net/http. Measure package-wide changes next. Keep Rust macro name
  vetoes offline. They remove correct hints as well as all five mismatches.
- **D · [Native watcher resumption](engine/CYCLE41.md).** Under deliberate
  event loss, the first navigation request found the new symbol in
  318 ms. On unchanged files the first request after a pause became
  slower. Investigate verified stale reads and simultaneous requests.

## Fortieth cycle · Review follow-ups and graph evidence

- **A · [Git review follow-ups](navigation/DIFF40.md).** A snapshot and
  row number recover bounded before/after lines and omitted indirect
  paths in the offline prototype. Twelve reviews took 24 calls instead
  of 29 and 13,380 estimated output tokens instead of 17,596. Next test
  larger multi-hunk changes and measure the cost of the missing lines.
- **B · [TypeScript export edits](engine/MAP40.md).** Adding or removing
  an unrelated export in VS Code's `arrays.ts` took 76 parses instead
  of 175 with equivalent graph, map and import facts. Next isolate
  incomplete proofs for the 21 remaining callers and 54 target loads.
- **C · [Go packages](navigation/GO40.md) and [Rust macros](navigation/RUST40.md).**
  The offline Go probe recovered 521/586 calls with both endpoints
  matching. Test package invalidation and other build configurations
  before integration. Writer 31 adds neutral Rust macro argument sites
  at 64 of 116 missing compiler locations. Check test-only imports and
  definitions inside configuration macros before promoting any calls.
- **D · [Native watcher load](engine/CYCLE40.md).** Six busy workspaces
  and a seventh interactive root. An intentionally dropped notification
  took 29.24 s to recover during backoff. Test targeted freshness checks
  after idle periods without increasing ordinary warm request cost.

## Thirty-ninth cycle · Review budgets and active workspaces

- **A · [Git review budgets](navigation/DIFF39.md).** The offline compact
  report kept 35/35 labels and all visible direct evidence. With writer
  30, twelve reviews cost 9,510 → 7,695 estimated tokens. The holdout
  lost all 17 indirect paths. Next measure follow-up calls and tokens
  for source excerpts and omitted paths on larger reviews.
- **B · [Incremental maps](engine/MAP39.md).** Reuse anchors and bridges
  across edits that preserve trusted calls, imports and containment.
  All 96 subset maps matched recomputation. Next profile the 175 parses
  triggered by an unrelated export in a widely imported file.
- **C · [Cross-file graph](navigation/GRAPH39.md).** Classified 38 hints.
  Direct Python test pairs rose from 24 to 39 of 62, with 23 hints left.
  Investigate Go package scopes and build constraints. Check Rust source
  joins and mock targets before promoting any unique-name candidates.
- **D · [Watcher load](engine/CYCLE39.md).** The [90-minute run](engine/CYCLE35.md#longer-run)
  showed stable settled memory. Fixed a disappearing-file race. Filtering
  ignored event bursts cut host CPU from 21.56% to 3.76% of one core.
  Next measure sustained mixed writes, tail latency and missed events
  across more concurrent roots.

## Thirty-eighth cycle · Watch performance and Git review

- **A · [Idle reconciliation](engine/CYCLE38.md).** Median warm sweep
  CPU fell from 507 to 289 ms. Automatic native event watchers can
  extend the safety interval up to 30 seconds. Measure sustained noisy
  roots and missed notifications under queue pressure next.
- **B · [Incremental maps](engine/MAP38.md).** Isolated edits reuse
  anchors and bridges under explicit guards. Next profile common edits
  with cross-file calls and imports that still require a full refresh.
- **C · [Imported submodules](navigation/IMPORTS38.md).** 387 additional
  scoped Python sites on the pinned checkout with no previous sites lost.
  Keep shadowing and incremental parity checks.
- **D · [Git diff and related tests](navigation/DIFF38.md).** Matched
  35/35 labels and surfaced 24/62 direct pairs with 38 separate hints.
  On a larger review, 15/15 non-test files received a slot. Keep Git
  review as a dedicated track. Next bound indirect test evidence and
  measure first-screen coverage and total review cost on larger changes.

## Thirty-seventh cycle · Review navigation and file events

- **A · [Python calls](navigation/IMPORTS37.md).** Imported registration
  decorators and unrelated literal patches now permit 384 more scoped
  invocation sites on the pinned checkout. Retain the conservative gates.
- **B · [Historical reviews](navigation/REVIEW37.md).** All 35 labels
  matched across three histories. Only 7 of 62 direct test pairs were
  visible as verified calls. Check submodule imports and the effect of
  truncation before expanding the review surface.
- **C · [Cross-call context](navigation/CONTEXT37.md).** Keep full replies.
  Known projections saved 2.9% across 64 sessions and cost 15.2% extra
  in the first-reuse-loss scenario.
- **D · [Native wakeups](engine/CYCLE37.md).** Optional integration kept
  periodic recovery. On VS Code an early edit after a sweep fell from
  5.51 s to 0.71 s. Next profile idle scans, declaration invalidation and
  map refresh on large checkouts, then test sustained noisy workspaces,
  native queue overflow and portability before considering default use.

## Thirty-sixth cycle · Faster reads and navigation after edits

- [Read performance, native wakeups and Git review](engine/CYCLE36.md).
  Warm default requests opened two SQLite connections instead of four.
  Median single inspect fell from 5.13 to 3.99 ms with identical replies.
  The event prototype saw edits in 93 ms median and recovered a lost hint
  in 4.61 s, with extra idle CPU. The review prototype separated 14
  unique-name test hints for synapse_orient from verified paths.
  Next validate imported Python calls and shadowing across review tasks,
  then measure cost per task. Keep event and review experiments offline.

## Thirty-fifth cycle · Peak memory and first use after upgrading

- [Simultaneous wakeups and verified database clones](engine/CYCLE35.md).
  Four edited VS Code partitions reached a median peak of 179.95 MiB
  USS with the startup reserve versus 169.38 MiB without it. A private
  APFS clone reused 1,447 of 1,448 files after an offline edit. Next
  check the longer soak and Linux native cloning on supported storage.

## Thirty-fourth cycle · Shared watcher contention and lifetime

- [Wake latency, process lifetime and legacy migration](engine/CYCLE34.md).
  During four concurrent edit batches a small wake fell from 2,030 to
  182 ms on macOS and from 1,801 to 181 ms on Linux. Resource counts
  returned to baseline across 1,000 restarts. Keep separate stores while
  PID-only clients can stop the host. Next measure peak private memory
  during simultaneous large wakeups and longer sessions.

## Thirty-third cycle · Multi-client automatic watcher

- [Local control, legacy isolation and watcher cost](engine/CYCLE33.md).
  Twelve independent MCP clients shared one process on six roots.
  On the smaller cycle 32 set, median post-edit watcher USS fell
  from 177.23 to 53.06 MiB. Keep the separate store opt-in. Next
  measure Linux behavior, memory growth and queue delays under
  concurrent large edits and small workspace wakeups.

## Thirty-second cycle · Shared watcher prototype

- [Independent sessions, crash recovery and private memory](engine/CYCLE32.md).
  On six roots including VS Code, median post-edit watcher USS fell
  from 200.67 to 77.24 MiB. Two slots worked well in this sample.
  Keep the prototype isolated. Next verify multi-client control,
  legacy PID safety and retirement after the final workspace sleeps.

## Thirty-first cycle · Concurrent wake and memory

- [Launch coordination, shared memory and event loss](engine/CYCLE31.md).
  Sixteen simultaneous callers for one workspace launched one child.
  Next prototype independent workspace shutdown in a shared watcher and
  measure private memory. Keep process isolation until stop, upgrade
  and crash recovery work independently. Native events require recovery
  scans on overflow and a fallback for missed notifications.

## Thirtieth cycle · Watch CPU and upgrade handoff

- [Polling, concurrent wake and native event probes](engine/CYCLE30.md).
  Warm polls used 43–51% less CPU on five snapshots. Keep periodic
  reconciliation. Next measure Python startup and lock waits during
  simultaneous wakes. Check native event overflow and new directories
  before using notifications to skip polls.

## Twenty-ninth cycle · Idle wake and branch selection

- [Git history replay and storage measurements](engine/CYCLE29.md).
  Carry a verified branch hint across idle shutdown, handle changing
  grammar sets and avoid copying indexes for tiny independent changes.
  Prefer copy-on-write where available. Keep compression experimental.

## Twenty-eighth cycle · Branch snapshots under watch

- [Production branch returns](engine/CYCLE28.md). Cache two recent trees
  per checkout within the global budget. Include staged and untracked
  files in the current crawl. The first return paid for both captures in
  five high-impact move workloads. Keep measuring naturally occurring
  branch switches, especially one-way switches and low-impact moves.
- The [branch-switch study](#research-backlog--branch-switches-in-one-workspace)
  continues with restart behavior, disk traffic and selection criteria.

## Twenty-seventh cycle · Adaptive reuse and branch returns

- [Worktree decisions and branch snapshots](engine/CYCLE27.md). For an
  incremental donor, estimate the impact of missing paths before copying.
  Measure the decision on natural worktree creation traces and revisit
  the threshold if common unchanged checkouts pay more than the savings.
- Keep one immutable branch snapshot in research only. Evaluate admission
  after an expensive switch or repeated returns. Count capture, restoration,
  publication, temporary disk use and eviction against the cache budget.
  Continue the [branch-switch study](#research-backlog--branch-switches-in-one-workspace)
  with concurrent readers, interrupted switches, conflicts and rebases.

## Twenty-sixth cycle · TypeScript invalidation

- [Imported calls and incremental edits](engine/CYCLE26.md). Writer 27
  tracks named calls by module path alongside base-class calls. Keep
  name-based invalidation for actual changes to declaration identities.
- Next, measure the cost of reconciling divergent worktrees with the new
  dependency tracking. Compare body edits, changed exports and file moves.
  Include cold builds, copied databases, rejected copies and disk usage.
- Keep the [branch-switch study](#research-backlog--branch-switches-in-one-workspace)
  independent of worktree reuse. Compare repeated switches against the
  existing mutable index before introducing any persistent snapshots.

## Twenty-fifth cycle · Reuse after edits

- [Incremental checksum experiments](engine/CYCLE25.md). Check main
  checkout edits, live WAL readers, interrupted publication and graph
  corruption before and after a legitimate edit.
- Evaluate the cost of copying a changed donor when the target also moves
  widely referenced files. Compare predicted dependency fan-out with
  measured work. Include body-only edits, renames and rejected donors.
- Measure long-lived hit rates, including checkouts using older stamps and
  changes to the set of indexed languages. Keep branch snapshots separate.

## Twenty-fourth cycle · Verified SQLite reuse

- [Production worktree measurements and failure cases](engine/CYCLE24.md).
  A first index can reuse the main checkout after a verified clean build.
  Each checkout publishes its own database. Explicit rebuilds remain independent.
- Measure the hit rate after ordinary edits on the main checkout before
  considering a new trust mechanism. The first incremental write can
  invalidate the full-build checksum. Avoid hashing the entire database
  on every edit. Explore storing independent evidence for changed partitions.
- Repeat on a quiet host, especially edited checkouts, and measure disk
  pressure and temporary file use across many simultaneous checkouts.
  The separate [branch-switch study](#research-backlog--branch-switches-in-one-workspace)
  remains open.

## Twenty-third cycle · Background maintenance and worktree reuse

- [Index retention and idle watch](../docs/installation.md#automatic-index-cleanup).
  Verify automatic sleep, lock release, edits while stopped, restart, optional
  daily collection and recovery after eviction. Repeat on a long session
  with frequent checkouts and multiple agents. Measure peak and retained
  disk, CPU, RSS and time to the first correct result after wake.
- [SQLite worktree experiment](engine/CYCLE23.md). Keep reuse experimental
  until donor completeness, target identity, interruption handling and
  atomic publication have been verified. Recheck timing on a quiet host.

### Research backlog · Branch switches in one workspace

Cycles 28 and 29 cover repeated transitions, idle wake, a merge conflict,
a rebase and branch deletion. Continue with natural sequences from more
repositories, including one-way switches and long-lived dirty worktrees.
Track peak temporary storage, physical writes and elapsed wake time. Check
whether the name lookup overestimates common identifiers or misses costly
additions. Evaluate compression for cold copies under disk pressure.
Keep clean rebuilds as the reference.

## Twenty-second cycle · RC2 preparation

- [Workspace retention and updates](../docs/installation.md#worktrees-branch-switches-and-index-cleanup).
  Verify isolated worktree indexes, branch switches, removal during watch,
  recent-use protection, active SQLite readers and explicit cleanup.
  Test a live 0.7.0 daemon transitioning from writer 15 to writer 26.
  Keep online checks opt-in and interactive. Test the exact pinned
  uv installation path in a disposable tool directory.
- Include all test modules in Windows CI. Preserve separate parser
  groups and check that each module belongs to exactly one shard.
- Follow up with a long-running session exercise. Measure retained disk
  after repeated worktree creation and removal, active watch count and
  idle CPU. Evaluate opt-in idle shutdown before automating eviction of
  workspaces that still have a live watcher. Test path reuse after removal.

## Remaining RC2 work

1. Compare compact weak matches, import recovery with nearby declarations
   and token estimates against the fixed panel and import-sensitive tasks.
2. Profile warm navigation readiness and mass checkout reconciliation.
   Compare equivalent worktrees before experimenting with shared parse
   results. Preserve per-worktree database and watcher isolation.
3. Run a blind task comparison on the current pinned projects with shell
   tools, 0.7.0 and the RC candidate. Measure correctness, evidence, calls,
   total tokens and elapsed time. Check upgrade and rollback before tagging.

## Twenty-first cycle · 2026-12-12

[Go and Rust parsing](engine/CYCLE21.md) now rejects impossible local
targets before walking syntax ancestors. Across eight projects parse
CPU fell 17.1% and elapsed indexing time fell 8.7%. All 64 builds
preserved the indexed graph. Go database growth reflects additional
containment edges, longer IDs and a partial index. Most extra Rust
tokens describe extraction limits or additional search candidates.
Retain these semantics for the release candidate.

## Twentieth cycle · 2026-12-12

[Six pinned builds](engine/CYCLE20.md) took 12.46 s at cycle 19 versus
29.85 s at 0.7.0. SQLite storage rose 6.2% across the six databases.
Cycle 20 reused immutable negative resolution results and cut CPU in
relation construction by 6.2% with 286,687 matching sites. Keep existing
SQLite settings. Follow up on Go database growth and Rust context cost
before extrapolating the results to larger projects.

## Nineteenth cycle · 2026-12-12

[TypeScript module analysis](engine/CYCLE19.md) now shares the parser
traversal. Paired parse CPU fell 11.1% on VS Code base and editor.
Per-caller reuse cut import path computations from 12,329 to 2,839.
Graphs, import facts and 944 navigation responses matched. Full-build
timing was inconclusive. Keep parse, reconciliation and write timings
separate when investigating the remaining costs.

## Eighteenth cycle · 2026-12-12

[Per-file binding lookup and scope collection](engine/CYCLE18.md)
reduced median forced-build CPU by 20.7% across four C# projects and
17.2% across two Python roots. CPython peak RSS rose by 7 MB. All
56 builds retained the graph, map and search results. The changed stages
also improved on the repeated Scriban edit. Whole-worker results varied
with process order. TypeScript remains a control.

## Seventeenth cycle · 2026-12-12

[Cross-language build replay](engine/CYCLE17.md) compared cycles 15 and
16 on 15 roots. All 120 builds preserved their graph, map and search
digests. Go and Rust consistently used less CPU. The C# aggregate rose
5.7% and needs follow-up. A per-name binding lookup reduced reference
phase CPU by 41.7% in a separate C# prototype with identical relations.
Check end-to-end effects and memory before changing the engine.

## Sixteenth cycle · 2026-12-12

Started from `6be0c0f`. The [C indexing comparison](engine/C16.md) found
5.3% lower CPU time and 4.5% lower elapsed time across the four C roots.
Cycle 15 symbols, relations and all 512 navigation responses matched.
The aggregate is back near cycle 14, with a remaining zlib recovery cost.

## Fifteenth cycle · 2026-12-12

Started from `ef552bd`. Schema 7, writer 26 and extractor 18. The
[C recovery check](navigation/C15.md) matched 159 of 166 active zlib
function definitions by full range, up from 144. Clang confirmed all
31 new zlib calls and nine additional curl calls. The remaining zlib
gaps include macro wrappers, split declarations and conditional code.

## Fourteenth cycle · 2026-12-12

Started from `9d24c64`. Schema 7, writer 25 and extractor 17. The
[C comparison](navigation/C14.md) matched both endpoints of 675 direct
calls against Clang. A further 162 libuv calls could not be checked on
macOS. Zlib still lacks call proofs. Investigate declaration modifiers
and verify any recovery rule against the compiler before broadening it.
The 64 C probes cost 1.9% more tokens. Median forced indexing time
across the four C roots rose by 9.5%.

## Thirteenth cycle · 2026-12-12

Started from `8fcfa06`. Schema 7, writer 24 and extractor 16. The
[Rust compiler check](navigation/RUST13.md) matched both endpoints for
222 of 253 trusted calls across Tokio and serde_json with float_roundtrip.
The other 31 Tokio calls remain unverified. Corrected signatures retain
documentation, source positions and handles. The 64 Rust probes cost
0.3% more tokens. Keep coverage explicit. Test import-sensitive tasks
before changing sibling selection.

## Twelfth cycle · 2026-12-12

Started from the [four-language audit](navigation/POLYGLOT.md) at
`900d9f7`. Schema 7, writer 23 and extractor 16. Both default tools stay
in place. Rebuild once and refresh handles after owner changes.

- [C#](navigation/CSHARP12.md) eliminated the 260 wrong trusted invocation
  targets in the Scriban compiler comparison, retaining all 327 previously
  correct sites and matching 1,736 in total. FastMember matched 16 with
  zero disagreements. Many calls remain unresolved or ambiguous.
- [C](navigation/C12.md) gained 297 functions in curl and stopped treating
  type uses as declarations. References remain neutral.
- [Go and Rust](navigation/OWNERS12.md) gained qualified owners and
  same-file call evidence. All 82 tested active Go targets agreed with
  go/types. Rust lacks a compiler comparison.
- [Paired navigation replay](benchmarks/PRIMARY.md) checks four projects
  per language. Keep the four controls separate while changing the engine.
  Recheck Rust target accuracy and context cost before considering an RC.

## Eleventh cycle · 2026-12-12

Started from `0e5a95f`. Keep both default tools and schema 7. Writer 22
requires one rebuild. The reference extractor stays at 15.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [A · Parser](engine/PARSER11.md) | Joint query and ordered owner lookup. Forced wall time 9.59 → 8.66 s. All 16,734 parsed files matched on the full archive. | Profile Python scope traversal and TypeScript binding captures independently. |
| [A · Watch](engine/WATCH11.md#integrated-comparison) | Reuse bridges for equivalent retargets. Median integrated wall time 440 → 302 ms. Import timing varied by run. | Count reparsed dependents after line shifts and import retargets. |
| [B · Graph](navigation/TYPESCRIPT11.md) | Widget comment and body edits went from eight extra parses to zero. Parent changes still reparse eight. | Separate name and path invalidation on the 197-dependent lifecycle case. |
| [B · DI](context/DI11.md) | Follow one named forwarding module after direct misses. 877/884 confirmed sites. | Classify inline constructors without inventing an implementation handle. |
| [C · Paths](context/PATH11.md) | Known intermediate supported. [Blind sessions](benchmarks/TRIAL11.md) scored 12/12 in both groups, with 21 → 15 calls and 6% fewer visible tokens. | Test longer legs and measure how often a task supplies the intermediate. |

## Tenth cycle · 2026-12-12

Started from `b81ec61`. Keep both default tools and schema 7. Writer 21
and extractor 15 require one rebuild.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [A · Cold builds](engine/COLD10.md) | Build FTS once in private staging. Median wall time fell from 15.55 to 12.19 s on 1,447 files. | Separate tree construction, query matching and Python projection costs across languages. |
| [A · Watch](engine/WATCH10.md#integrated-comparison) | Reuse unchanged bridges. Integrated one- and four-file declaration batches fell from 381 to 255 ms and 452 to 293 ms. | Measure edits that change imports or retarget cross-file calls. |
| [B · Graph](navigation/TYPESCRIPT10.md) | 96/115 super calls scoped. Intermediate edits can now cost more. | Evaluate early rejection of unchanged class facts and inspect blocked methods on List. |
| [B · DI](context/DI10.md) | 871/884 confirmed sites. Support immutable local string keys and two canonical refinements. | Investigate named re-exports with competing paths and cycle checks. |
| [C · Alternatives](context/PATH10.md) | A second route recovered six of seven branch cases. Both [live groups](benchmarks/TRIAL10.md) scored 12/12 with 17 calls. Keep the prototype in research. | Test an explicit intermediate when the desired branch is known. |

## Ninth cycle · 2026-12-12

Started from `db15689`. Keep both default tools and schema 7. Writer 20
and extractor 14 require a one-time rebuild.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [A · Engine](engine/CYCLE9.md#integrated-watch-and-cold-comparison) | Watch median fell from 197 to 157 ms for one edit and 209 to 155 ms for four. Cold time rose 5.3% on 1,447 files. | Separate parsing, base evidence collection and index construction costs on cold builds. Include graph-changing watch edits. |
| [B · Graph](navigation/TYPESCRIPT9.md) | 91/115 scoped super calls on VS Code base, up from 32. Imported calls retain explicit qualifiers for watch. | Try one additional inheritance hop with intermediate member and changed-module barriers. |
| [B · DI](context/DI9.md) | 856/884 confirmed sites on the full archive, including all ten descriptors. The import lookup change cut median query time from 75.9 to 20.3 ms. | Test immutable local keys and canonical refinements. Keep runtime selection outside the graph. |
| [C · Agent trials](benchmarks/TRIAL9.md) | Both arms scored 17/18. Last-hop excerpts needed 25 calls versus 19 with all hops. Keep the existing opt-in mode. | Investigate why alternate routes trigger repeat line requests. Include multiple independent sessions per task. |

## Eighth cycle · 2026-12-12

Started from `53ce918`. Keep the two default tools, full handles and schema 7.
Writer 19 and extractor 13 require one rebuild.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [A · Engine](engine/CYCLE8.md#integrated-comparison) | On 1,447 VS Code files the median watch batch fell from 193 to 120 ms for one edit and 365 to 132 ms for four. Cold results were inconclusive. | Profile the remaining exceptional-name scan and referring-file lookup on a full checkout. Repeat cold builds on a quiet host. |
| [B · Graph](navigation/TYPESCRIPT8.md) | 32 of 115 explicit super calls gained scoped targets. No other invocation changed. | Check imported bases with unambiguous relative module bindings and watch invalidation. |
| [B · DI](context/DI8.md) | Opt-in DI inspection matched 833 of 883 compiler labels in a selected subset, including call lines. Coverage is always partial. | Run on the full tree, classify misses and measure descriptor support against negative controls. |
| [C · Agent trials](benchmarks/TRIAL8.md) | Both arms scored 18/18. Excerpts saved four calls across six questions at 7.4% more visible tokens. Keep them optional. | Compare selective source at individual hops on repeated trials, including alternate routes. |

## Seventh cycle · 2026-12-12

Started from `105fa8b`. Keep two default tools, full handles and schema 7.
Writer 18 and extractor 12 require a one-time rebuild.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [A · Engine](engine/CYCLE7.md) | The integrated watch body revert fell from 390 to 176 ms. Stream resolution facts and reuse a valid map only for verified unchanged graphs. | Profile multi-file watch bursts and the cost of global resolution facts. Include cold-build and memory measurements. |
| [B · Graph](navigation/TYPESCRIPT7.md) | 2,011 more scoped call sites in VS Code base, including 1,909 nested helpers. Most were tests. | Start with explicit super calls on a unique local class. Keep dynamic overrides separate. |
| [B · DI](context/DI.md#cycle-7--implementation-targets) | Joined 883 registration sites in the filtered compiler inventory. 131 of 614 base declarations had multiple classes. Keep the compiler offline. | Evaluate a bounded core probe against these labels with wrong-factory and dynamic-binding controls. |
| [C · Source](context/PATH7.md) | Keep path excerpts opt-in for explanations. Fixed replay cost 14.5% less than separate line lookups. | Investigate why agents still fetch entire functions after a successful path. |
| [C · Agent trials](benchmarks/TRIAL7.md) | Across two rounds cycle 6 used 0.5% fewer visible tokens than cycle 5. Excerpts saved 5.2% on aggregate versus cycle 6, with high run-to-run variation. | Use harder held-out questions, more projects and independent repetitions. Avoid inferring billing savings from visible text. |

## Sixth cycle · 2026-12-12

Started from `83a67ea`. Keep schema 7, full handles and the same two default
tools. Writer 17 and extractor 11 require a one-time rebuild.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [A · Engine](engine/CYCLE6.md) | Skip identical dependent writes and reuse valid maps on unchanged scans. Narrow invalidation for TypeScript function edits. Keep integer endpoints offline despite 14–20% smaller scratch databases. | First profile the body-only watch regression (476 → 765 ms), including resolution tables and map refresh. Audit all readers before any key migration. |
| [B · Graph](navigation/TYPESCRIPT6.md) | The fixed TypeScript path replay improved from 0/32 to 32/32 and ordinary inspection reached 31/32. Python paths stayed at 28/32. Avoid inferring class membership for a bare call. | Label nested helpers and inherited or overridden methods. Include negative controls and held-out projects. |
| [B · DI](context/DI.md) | Compiler checks confirmed all three bindings at 320 sites. The spelling probe accepted two synthetic lookalikes. Keep registrations offline. | Require registrar identity and distinguish one service from multiple implementations. |
| [C · Agent trial](benchmarks/TRIAL6.md) | Eight blind sessions scored 12/12 per arm. Calls fell from 19 to 17 and visible tokens rose 6%. | Compare path with optional targeted call-site source. Expand beyond these four questions before estimating general savings. |

## Fifth cycle · 2026-12-12

Started from `checkpoint/optimization-cycle-4` (`a018c8e`). Keep two
default tools and full handles. Schema 7 stays in place. Python module
calls require writer 16 and extractor 10. The reference fingerprint change
requires one rebuild when upgrading.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [A · Engine](engine/CYCLE5.md) | Full VS Code forced build times were 395 s on 0.7.0, 217 s on cycle 4 and 187 s on cycle 5. All symbols matched and five Python call sites gained scoped evidence. Keep integer endpoint keys, parallel parsing and cross-worktree reuse offline. | Profile unchanged scans and edit propagation on large checkouts. Include the CPU and RSS cost of invalidation. |
| [A · SQLite](engine/LOOKUPS5.md) | Keep both the file-scoped class queries and the partial unresolved-reference index. Across two full VS Code passes single-symbol p50 fell from 68–70 ms to 2–4 ms. Budget for approximately 12% additional index storage on this snapshot. | Repeat across repository sizes, measure writes and test the storage crossover. |
| [B · Graph](navigation/MODULE_CALLS5.md) | Keep Python module resolution and bidirectional traversal. All 1,615 prior hits survived. With the new bindings, searching both ways found 6,940 of 6,968 reachable pairs within five hops, up 500 from forward search. | Audit hidden mutations, watch invalidation and unreachable endpoints on other projects. |
| [B · Independent labels](benchmarks/CHAINS.md) | On 64 source-labeled questions, the path arm verified 28/32 Python routes up from 2/32. Both versions missed all 32 TypeScript routes. | Combine lexical binding and named-import proofs. Import-only binding could complete just one of these chains. |
| [C · Context](context/STATUS.md#cycle-5) | Support explicit snippet byte columns. Correct selection recovered all 750 previously ambiguous cases. Keep session-bound selectors offline with only 3.4% savings. | Test real agent selection and edit recovery. Revisit import retrieval and token calibration. |

The deterministic question replay scores returned evidence. It leaves
autonomous task success, total agent context savings and DI binding
precision open. Keep the 25–35% target for a separate blinded study.

## Fourth cycle · 2026-12-12

Started from `checkpoint/optimization-cycle-3` (`61bed23`). The default
two-tool profile, persisted handles, schema and writer contract stay unchanged.
The 310-case inspection replay and the separate 224-response navigation
replay matched cycle 3 byte for byte. A stdio client exercised both new
modes, rejected inputs and the ordinary line fallback.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [Engine](engine/BUILDS.md) | Keep seven insert sizes and defer secondary indexes only on isolated forced rebuilds. Deferral cut summed build time by 22.4% on VS Code base + editor across two pairs. Peak RSS increased by up to 3.3 MB. Fixed a publication race also present with eager indexes. | Repeat on larger repositories, test Windows replacement and safe recovery of abandoned staging files. |
| [Paths](navigation/PATHS4.md) | Ship optional directed call search. It found 660/660 direct and 759/819 multi-hop pairs. The five-hop limit accounted for all 60 misses. | Check high fan-out and mixed-language graphs against independent evidence. |
| [Snippets](navigation/SNIPPETS4.md) | Offer Python call expressions on POSIX by request. Of 2,477 sites, 1,727 yielded a verified snippet and 750 were ambiguous. Keep the ordinary line window as the default. | Measure whether a site coordinate can disambiguate nested calls without adding a round trip. |
| [Handles](context/STATUS.md#cycle-4) | Keep full handles. Session integers saved 22.0% of request and response tokens in 696 replayed calls. Mixing valid sessions can redirect a number to another symbol. | Require safe identity under session mix-ups and measure schema, eviction and retry costs. |

The 25–35% goal concerns complete agent tasks. These component measurements
cannot establish that result. Independent task labels and DI declaration
validation remain open.

## Third cycle · 2026-12-12

Started from `checkpoint/optimization-cycle-2` (`56e9c72`). Two changes
are in the local integration branch. Existing requests keep their default
projection. The SQL schema and writer contract are unchanged.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [E3/E5/E6 · Engine](engine/BUILDS.md) · `3c0c498`, `4c50589` | Keep batches of up to 64 relation inserts. Across four observations per arm median rebuild time fell from 5.764 to 3.833 s on VS Code base and 2.204 to 1.778 s on Synapse. The first pairs used 4–12 MB more peak memory. Keep index deferral and parse caching offline. | Measure a bounded set of prepared statement shapes on a larger graph, compare RSS and test failure recovery for deferred indexes. |
| [C5 · Inspection focus](benchmarks/FOCUS.md) · `bf9d4a2`, `494a46b`, `8343ecd` | Offer optional priority within the same budget. On 64 source lookups, default sequential access took 96 requests, source priority 69, direct line access 64. | Compare full task cost and correctness on unseen cases. Include the cost of displaced relations and imports. |
| [C1/C2/C3 · Context](context/STATUS.md#cycle-3) · `694d6af` | The offline module lookup recovered 466/474 imports. Tagged numeric IDs saved 23–25% of response tokens. Keep full handles and the current hard limit. | Test cross-call ID costs and stale snapshots. Include unknown module names. Evaluate a calibrated token estimate across languages. |
| [N1/N2/N3 · Navigation](navigation/CYCLE3.md) · `8172ad5` | Offline AST windows covered 2,418/2,477 calls. A bounded search found 759/819 multi-hop pairs in a filtered Python graph. | Cap parsing, adjacency reads and wire size. Test independent labels for control flow and arguments. |

The default output matched the second checkpoint byte for byte in the
310-case inspection replay and the separate 224-response navigation replay.
Both MCP tools fit their combined 800 estimated token ceiling on Python
3.12 and 3.14. A real stdio client exercised every focus and invalid
combinations. These checks do not establish end-to-end agent accuracy.
The 25–35% task cost target and DI validation remain open.

## Second cycle · 2026-12-12

The local integration branch starts this cycle at
`checkpoint/optimization-cycle-1` (`4db7cc9`). See [coordination](COORDINATION.md)
for the branch tips. The changes below are local and unreleased.

| Track | Result and decision | Next experiment |
| --- | --- | --- |
| [E1/E3 · Engine](engine/SQL.md) · `1418f94` | On 520 VS Code base files, a scratch SQLite index lowered common-name p95 from 4.14 to 1.32 ms. Overall p95 went from 4.26 to 4.66 ms and backup size grew 9.8%. Keep it offline. | Defer secondary indexes until after bulk inserts on a disposable rebuild. Compare fresh time, peak memory, integrity and edit parity. |
| [C1 · Context](context/STATUS.md) · `78ab982` | Structural selection saved 10.8% on 232 singles and 7.7% on 77 triples. Two of four import handles remained unresolved. Retain the current default. | Recover indexed imports with their binding spans. Check aliases and multiline imports on held-out tasks and include recovery calls. |
| [N1 · Navigation](navigation/STATUS.md) · `003f142` | Direct source access is available for one symbol and a known line. All 64 target lines matched on Synapse and VS Code base. The 32 distant sites took 32 calls instead of 64. | Compare enclosing-block windows on guard and argument questions. Measure stale-site detection after reindexing. |
| E7 · Upgrades · `2afb749` | Automatic repair now preserves a live newer daemon. An MCP process using contract 15, started before a simulated upgrade to 16, returned restart guidance for both tools. The daemon kept its PID. | Measure watch CPU and edit bursts. Already-running installations without this guard still need a restart. |

The line fix in `56691cb` restored blank rows and aligned Unicode handling
with parser coordinates. Replaying C1 on integration added one o200k_base
token to each strategy's single total and one to each triple total. Other
reported measurements were unchanged. The inspection schema plus orientation
schema total 736 of 800 estimated tokens. The 64 line lookups are mechanical
checks. End-to-end agent accuracy, the 25–35% context goal, shorter handles,
token calibration, paths and DI validation remain open.

## First cycle · 2026-12-12

See [coordination](COORDINATION.md) for branch ownership and the
[benchmark protocol](benchmarks/BASELINE.md) for integration checks.

| Track | Decision | Next experiment |
| --- | --- | --- |
| [E1/E2 · Engine](engine/STATUS.md) | Keep the early rejection in integration. The 310 inspection responses matched. Total warm wall time fell 7.9% across eight repetitions of this mix. | Profile cold and warm runs on VS Code. Investigate assembly costs, slow SQL and query plans under E3. |
| [C1 · Context](context/STATUS.md) | Keep the original roster. Three nearest non-imports exposed six of eight labeled declarations but hid four of four import handles. | Compare a mixed roster and bounded import recovery. Count every follow-up call. |
| [N1 · Navigation](navigation/STATUS.md) | Keep direct opening offline. Three real caller examples needed two inspections versus one simulated source-only lookup. | Bind line requests to the original indexed snapshot. Compare block-aware context on tasks that require a guard or argument. |

Only E2 changes installed behavior in this cycle. C1 and N1 remain in
`research/`. The rest of the backlog below is open.

Keep stable IDs below when updating this file. For each completed experiment
record the date, commit, corpus, baseline, candidate, regressions, decision and
link to the report. Keep negative results so later sessions can build on them.

## E. Engine performance

**Goal** — lower latency, CPU, peak memory and disk cost for equivalent evidence.
Measure core operations separately from MCP startup, transport and model time.

| ID | Experiment | What to check |
| --- | --- | --- |
| E1 | Instrument discovery, hashing, parsing, resolution, SQLite reads and writes, projection and serialization. | Cold full build, unchanged reindex, first source, first usable graph, warm orient and inspect p50/p95/p99, SQL count, peak RSS, DB size. |
| E2 | Avoid rebuilding and serializing the entire response after each drop. Try cached section costs and batched drops with a final exact size check. | Count assembly calls, bytes serialized and CPU. Compare exact JSON, drop order, file tables, coverage and continuation tokens at budget boundaries. |
| E3 | Capture slow SQL with `EXPLAIN QUERY PLAN` on large graphs. Test covering and partial indexes, batched reads, integer join keys and materialized counts. | Rows scanned, queries per call, p95 and worst queries, index size, write amplification and migration cost. Test high fan-in, common names and huge files. |
| E4 | Compare connection reuse, WAL, cache and page sizes, mmap and `WITHOUT ROWID` where applicable. Profile readiness probes and repeated filesystem checks. | Concurrent throughput, lock waits, reader snapshots, cold start and stale detection. Change one variable per run. |
| E5 | Pipeline crawl, read, parse, resolve and write with bounded queues. Try parallel parsing, fewer AST walks, cheaper fingerprints and batched transactions. | Time by stage, files per second, peak RSS, deterministic IDs, edges and failed-file accounting. |
| E6 | Compare incremental parsing, content-addressed parse reuse across Git worktrees and selective invalidation. | No-op, body edit, signature change, rename, delete, import retarget and branch switch. Compare with clean rebuilds. Include grammar, query and parser versions in cache validity. Keep path-dependent resolution workspace-local. |
| E7 | Profile idle watch CPU, event bursts and concurrent agents. Reproduce old MCP processes competing with upgraded writers. | Edit-to-visible latency, missed events, lock recovery and startup after upgrade. A stale runtime should identify the mismatch without repeatedly displacing a newer writer. |
| E8 | If profiles justify it, prototype an immutable base plus deltas, compact in-memory adjacency, lazy resolution or a native hot loop. | Compare against tuned SQLite and Python first. Include build cost, memory, invalidation, recovery and packaging. |

### Evidence to reproduce

- [Large repository measurements](https://github.com/Locker-Room-Tools/synapse/blob/v0.7.0/docs/research/large-lookup.md)
  recorded full builds of 140 s for CPython and 367 s for VS Code, running
  concurrently. One CPython preview returned source in 129 ms. The graph still
  took 140 s. Two VS Code triples improved from 16–22 s to 15–77 ms with matching
  output hashes. Across 40 updated triples the median was 44 ms, p95 584 ms and
  maximum 1,884 ms. Re-profile the tail before choosing the next index.
- In a local profile of 77 Synapse triples, `enforce_budget` accounted for about
  43% of profiled inspection time. The budget loop assembled 945 candidates.
  One request serialized roughly 1.18 MB cumulatively for a 9,600-character cap.
  This is a CPU lead on a small corpus. Measure end-to-end effects separately.
- A long-lived MCP process reporting writer contract 13 failed twice against a
  workspace using contract 15. Reproduce the upgrade in isolation before choosing
  a recovery strategy. Preserve writer compatibility checks.

## C. Context efficiency

**Goal** — explore a 25–35% reduction in total task input tokens at equal answer
quality. This is a target. Savings from overlapping experiments cannot be added.

| ID | Experiment | What to check |
| --- | --- | --- |
| C1 | Compare the first ten top-level siblings with import filtering, the three nearest non-import declarations, structural ranking and a mixed strategy. | Same-file discovery, missing imports, duplicate peers, exact omitted counts, extra calls and total task tokens. Keep import evidence accessible. |
| C2 | Compare shorter unambiguous handle prefixes, numeric IDs and response-local references. | Count tokens including the legend. Reject ambiguous and stale handles. Test collisions, rebuilds and cross-call navigation. Keep stable internal identities. |
| C3 | Compare the current character estimate with a cheap calibrated estimate and optional exact tokenizers. | Error by language, payload type and tokenizer, estimation CPU and evidence retained. Preserve a deterministic hard size limit. |
| C4 | Deduplicate shared file rosters and repeated projections within a batch. Test omission of signatures already visible in source. | Include decoder instructions in cost. Test sparse results, truncated signatures and agents following relation handles. |
| C5 | Prioritize requested evidence within a fixed inspection budget. | Compare source lookups, visible sites, import and relation losses, calls and full task tokens. |

### Sibling pilot

Local offline replay on the Synapse `b6ee279` corpus using the v0.7.0 renderer.
The baseline takes up to ten top-level peers in source order. Of 2,200 sibling
entries across 232 singles, 1,741 were imports. In 101 responses all were imports.
The candidate selects up to three other top-level non-import declarations in the
same file, ordered by absolute distance from the selected start line, then line
and stable ID. Apply the selection **before** normal budget enforcement.

| Requests | Baseline tokens | Candidate tokens | Reduction |
| --- | ---: | ---: | ---: |
| 232 singles with both production and test callers | 291,133 | 245,507 | 15.7% |
| 77 consecutive triples from that set | 231,846 | 204,512 | 11.8% |
| 120 random singles | 122,593 | 98,850 | 19.4% |
| 40 consecutive triples from the random set | 107,229 | 85,447 | 20.3% |

Counts use `o200k_base` on inspection responses only. Across all 469 requests,
the relation sites matched after file-index normalization and every previously
visible source prefix survived. The pilot did not test agent decisions or query
speed. The prototype loaded full rosters. A production query must stay bounded.

Use the [inspection replay](https://github.com/Locker-Room-Tools/synapse/blob/v0.7.0/docs/research/inspection.md)
for the caller sample. For the random sample, select methods, functions and
classes ordered by stable ID and use `random.Random(42).sample(rows, 120)`.
Discard incomplete triples. On the 77 baseline triples the median estimate was
2,329 tokens versus 3,135 measured. 74 exceeded 2,400 measured tokens.
The current cap is in characters. Shortening the handle digest from 22 to 11
characters in saved responses suggested 11–13% savings before collision handling.
That simulation did not verify round trips.

## N. Navigation quality

**Goal** — reduce the calls needed to verify a claim while keeping its provenance.
Try extensions to the existing two tools before expanding the default surface.

| ID | Experiment | What to check |
| --- | --- | --- |
| N1 | Let inspect open a bounded window around a line within a selected symbol. Prefer complete AST blocks where practical. | Compare with sequential `src.next` calls. Check line bounds, stale hashes, overlapping windows and recovery of omitted context. |
| N2 | Include a few source lines around important use sites. Merge overlapping windows and skip already visible code. | Can an agent identify the guard, argument or error path without opening an entire caller? Measure displaced evidence. |
| N3 | Find bounded paths between two selected symbols with file, line, usage, confidence and resolution per hop. | Cap depth and nodes. Separate proven calls, neutral references and heuristic links. Report incomplete searches and cycles. |
| N4 | Resolve both the registrar and the implementation in DI registrations. Explore interface-to-implementation links and cross-file aliases. | Measure precision and recall on labeled positives and lookalikes. Keep registrations separate from calls. Extend language coverage only with fixtures. |

The [DI experiment](https://github.com/Locker-Room-Tools/synapse/blob/v0.7.0/docs/research/registrations.md)
matched TypeScript bindings on 320/320 selected VS Code sites. An unrelated local
`registerSingleton` also matched the spelling probe. Recall remains unknown.
This early spelling probe stayed offline. Version 0.8.0 ships a separate
[TypeScript registration lookup](../docs/tools.md).

## Shared evaluation protocol

- Start with Synapse and the pinned CPython and VS Code snapshots. Add FastAPI
  for imports, Roslyn for C# and Kubernetes for Go. Record commits, hardware,
  Python and grammar versions, cache state, sample sizes and repetitions. Report
  individual slow cases when there are too few samples for reliable percentiles.
- For engine-only changes, replay identical requests against the same snapshot.
  Compare serialized bytes where deterministic, plus index integrity and watch
  parity after edits. Preserve local-only indexing, explicit coverage, safe
  migrations and stable handle resolution.
- For agent-facing changes, update MCP descriptions, managed instructions,
  examples and contract tests together. Keep the response self-describing.
  Preserve distinctions between unknown, ambiguous, omitted and absent evidence.
- Build 50–100 tasks with known answers across repositories. Compare paired runs
  with identical model settings. Track correctness, unsupported claims, time to
  first useful evidence, tool calls, input tokens across the full conversation,
  and fallback file reads or searches. Separate frozen transcript checks from
  autonomous agent runs. Record trade-offs before promoting a candidate.
