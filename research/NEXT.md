# Starting 0.9.0

The previous series ended with cycle 80 and [v0.8.0](https://github.com/Locker-Room-Tools/synapse/releases/tag/v0.8.0)
at `99a123c`. Keep that tag as the comparison baseline. Use release-local
cycle numbers for 0.9. Cycles 1 and 2 retain the original identifiers
81 and 82 in files and replay commands. [Cycle 3](navigation/DIFF-0.9-03.md)
was originally planned as 83. Next is **0.9 cycle 122**.

**Decision made.** Implement the [semantic backend architecture](../docs/architecture.md#semantic-backend-architecture).
Delegate language semantics to existing analyzers. Keep the 0.8.0
structural engine working during migration and stop developing custom
language resolvers. Measurements guide adapter selection, rollout and
retirement of existing rules. The release date remains open.

## First ten minutes

Start in a worktree containing this file. Check `git status -sb` and
`git merge-base --is-ancestor 99a123c HEAD`. A directory called
`synapse` or a local branch named `main` can point at a much older
checkout. Keep unrelated worktree changes intact. For a second session
use a separate worktree from this commit and a separate data directory.

Read [AGENTS.md](../AGENTS.md) and this page. Pick the relevant report
below. The [roadmap](ROADMAP.md) is a history in reverse order. Older
plans, [branch assignments](COORDINATION.md) and release gates are historical.

From the repository root on macOS or Linux with Python 3.12+ and uv, run

```sh
uv sync --locked --extra dev --extra events
export SYNAPSE_DATA_DIR="$PWD/.ai/session-data"
.venv/bin/synapse grammars install
.venv/bin/python -m pytest -q research/navigation/test_review58.py tests/core/watch/test_shared.py
```

These tests use generated fixtures. They need no saved A/B logs or
external repositories. The Git review prototype requires POSIX.
Use the worktree interpreter to test changes. A client running the
installed release cannot exercise uninstalled changes. Give Synapse
the actual worktree root when navigating from a different session.

## 0.9 cycle 122 · Public release

1. Check [PR #76](https://github.com/Locker-Room-Tools/synapse/pull/76)
   for reviews, changes to main and successful checks on the final
   revision. Resolve outstanding feedback. Confirm the release date
   in the changelog and repeat affected checks after any edits.
2. Follow the [release checklist](../.agents/skills/release/SKILL.md).
   Once authorized, merge by rebase. Verify the resulting main tree,
   CI, package version, notes, sdist and wheel digest against the plugin
   pin before tagging. Reconcile any difference before publication.
3. Publishing the `v0.9.0` tag starts the release workflow. After it
   completes, verify PyPI, the GitHub release and the website. Install
   the plugins from both public catalogs using fresh profiles without
   local wheel constraints. Verify both tools before announcing them.

## 0.9 cycle 121 · Release documentation

[Quick start and the release notes](navigation/NATIVE-0.9-121.md) cover
client selection, upgrades and verified paths by language. The website
was tested with both the published list and a simulated 0.9.0 entry.

## 0.9 cycle 120 · Release pull request

[Hosted checks](navigation/NATIVE-0.9-120.md) exposed two Windows test
assumptions, a premature MCP disconnect in the Ubuntu launcher check
and a missing Windows cache directory. Both native clients listed both
tools on Ubuntu and Windows after the test fixes.

## 0.9 cycle 119 · Release integration

[The integrated build](navigation/NATIVE-0.9-119.md) includes the CLI and
site changes from main. The plugin manifests now share version 0.9.7
and pin the 0.9.0 wheel. Both upgrade scenarios passed on macOS.
The site now sends links to repository files to GitHub.

## 0.9 cycle 118 · Multi-project upgrade

[Two projects on the released 0.8.0](navigation/NATIVE-0.9-118.md)
retained old watcher sessions even when both clients closed. Stopping
each session allowed the candidate to upgrade both projects. New edits
appeared through the original handles and the older clients could not
displace the newer writer.

## 0.9 cycle 117 · SQLite readers during repair

[The installed replay](navigation/NATIVE-0.9-117.md) reproduced a
121.585-second delay. A busy journal switch now retries for up to
five seconds. A blocked publisher and its waiter both returned errors
within seven seconds in the paired run. Both succeeded without a
second request when the reader closed during publication.

## 0.9 cycle 116 · Go index upgrade

[The first edit](navigation/NATIVE-0.9-116.md) exposed reuse of an old
shared process after a successful index repair. Registration now checks
the extraction fingerprint. Writer 44 invalidates mixed indexes. The
stopped and live upgrades matched the clean graph before and after the
edit. A second project on the old host required a coordinated restart.

## 0.9 cycle 115 · Go helper delivery

[Both offline installations](navigation/NATIVE-0.9-115.md) verified
three explicit generic calls after updating the wheel and helper.
The Go query now retains ambiguous sites for compiler binding.
Plugin 0.9.4 pins the revised wheel. The running server kept its
previous helper until restart.

## 0.9 cycle 114 · Go path recovery

[Three held-out modules](navigation/NATIVE-0.9-114.md) exposed seven
missed Go calls with explicit type arguments. Fixing the span lookup
recovered ten paths, reaching 173/173 with 32/32 controls rejected.
Two free-start sessions passed 10/10. Keep the existing descriptions.

## 0.9 cycle 113 · Handle and file selection

[The paired check](navigation/NATIVE-0.9-113.md) found that Sol
avoided two extra same-name definitions. The added instruction cost
more than the saved traffic across 12 tasks per arm. On Apple neither
arm obtained the requested source and the reminder arm gave four
unsupported values. Keep current descriptions and explicit scope.

## 0.9 cycle 112 · Candidate inventory

[The rehearsal](navigation/NATIVE-0.9-112.md) reconstructed the pending
work in an isolated clone and checked the full staged diff, sdist and
wheel. Both clients discovered plugin 0.9.3 on macOS. The actual
release commit, platform CI and public installs remain open.

## 0.9 cycle 111 · Plugin release readiness

[Both real clients](navigation/NATIVE-0.9-111.md) discovered the tools
through the staged marketplace on macOS. CI now checks the same path.
A local model recovered the worktree root on request but could still
attribute a same-name function to the wrong file. Keep the two tools
and existing guidance pending broader evidence.

## 0.9 cycle 110 · Plugin startup and platforms

[Two-turn checks](navigation/NATIVE-0.9-110.md) confirmed that a new
turn after readiness can use both tools in the same Codex thread.
The Rust driver worked independently in each macOS slot. The launcher
replay passed locally and now runs in the Ubuntu and Windows CI matrix.

## 0.9 cycle 109 · Plugin release checks

[Installed client checks](navigation/NATIVE-0.9-109.md) verified both
tools in Codex and Claude Code. Codex requires an explicit path. Claude
used the current project. OpenCode connected through its CLI adapter.
A cold Codex request can precede tool discovery. The local runtime
upgrade and offline checks passed on macOS.

## 0.9 cycle 108 · Plugin workspace selection

[Codex thread checks](navigation/NATIVE-0.9-108.md) confirmed that
Codex 0.177.4 launches the plugin in its cache. A matching absolute
request can now activate the host-authorized monitor. Two unrelated
roots stayed structural and a trusted Go worktree recovered after edits.
The plugin still requires explicit absolute paths.

## 0.9 cycle 107 · Plugin bootstrap and upgrades

[Both plugins](navigation/NATIVE-0.9-107.md) now use uv for shared,
verified installation and automatic parser setup before MCP starts.
Local Git upgrade and rollback worked. Codex requires absolute
workspace paths when launched from the plugin cache.

## 0.9 cycle 106 · Release candidate and plugins

[Codex and Claude Code](navigation/NATIVE-0.9-106.md) installed the
shared MCP and skill package from the local checkout and unpacked
sdist. The wheel package matched cycle 105. The upgrade notes cover
both connection methods. Publication and external CI remain open.

## 0.9 cycle 105 · Project setup after upgrade

[Repeated project setup](navigation/NATIVE-0.9-105.md) now preserves
a working managed command across a Python alias change. Previews
and writes agreed on both the upgrade and an edited command. All
nine captured files survived the upgrade and setup unchanged.

## 0.9 cycle 104 · Local release rehearsal

The [versioned installation](navigation/NATIVE-0.9-104.md) passed
local packaging, fresh setup and upgrade checks. A saved project
command still worked but repeated setup rejected a change from
python to python3 in the same tool environment. Cycle 105 resolved
this conflict. Cross-platform CI remains outstanding.

## 0.9 cycle 103 · Doctor instruction scope

The [installed comparison](navigation/NATIVE-0.9-103.md) distinguished
current and absent global instructions. Project setup now checks
the actual output path or skips the check when requested. Default
navigation and both tools returned the same evidence as cycle 102.

## 0.9 cycle 102 · Release readiness

The [fresh build](navigation/NATIVE-0.9-102.md) reproduced the cycle 97
wheel. A clean global install worked without optional tools. Local
tests exceeded 93% coverage on Python 3.12 and 3.14. Explicit user
scope in doctor still checked project guidance. Keep verification
experimental and resolve the scope discrepancy before the release cut.

## 0.9 cycle 101 · Offline Rust delivery

The [Rust replay](navigation/NATIVE-0.9-101.md) rejected six incomplete
updates and verified all three live saves. Restoring a locked crate
enabled a fresh server to verify unchanged source. The original
session recovered on the next save. A local call can verify even
with incomplete standard library metadata.

## 0.9 cycle 100 · Offline TypeScript and Python delivery

The [offline Node replay](navigation/NATIVE-0.9-100.md) verified
eight live saves and rejected four incomplete updates across two
installation orders. One Node runtime served both packages without
npm installation. Keep independent selections and complete packages.
The smaller layouts saved 32.3% on disk on the two small fixtures.

## 0.9 cycle 99 · Offline Roslyn delivery

The [clean host replay](navigation/NATIVE-0.9-99.md) verified the
same call and edit with a complete Release directory and with a
source build. The helper build required 18 local NuGet archives.
The dependency-free fixture restored separately with none. Staging
rejected a missing MSBuild host before switching the active version.

## 0.9 cycle 98 · Go delivery from release artifacts

The [offline comparison](navigation/NATIVE-0.9-98.md) rebuilt the
approved helper byte for byte with six local module files. A prebuilt
helper needed none of them on the target. Both installations retained
the active version after a truncated update and verified an edit with
a host SDK record and no ambient GOROOT.

## 0.9 cycle 97 · Five families before release

The [regression replay](navigation/NATIVE-0.9-97.md) matched all
146 ordered outcomes. Verified paths added 56 direct pairs with no
lost structural hits. All five families withdrew stale paths during
edits. The wheel still relies on separately provisioned tools for
verification. Keep the current five families and tackle delivery first.

## 0.9 cycle 96 · Capability and readiness

The [installed comparison](navigation/NATIVE-0.9-96.md) confirmed
that a healthy capability check covers both successful and unavailable
paths. Doctor now says that it tested no path when the fresh server
advertises verification. MCP instructions, grants and calls stayed
unchanged. Clean and upgraded Go installations also passed.

## 0.9 cycle 95 · Linked sources in Roslyn

The [linked project](navigation/NATIVE-0.9-95.md) built successfully
but one external document blocked verification even for a local call.
Moving the same source inside the project restored both paths and
identified the excluded caller. Doctor advertised the capability in
both trusted layouts. Keep trust scoped to the project.

## 0.9 cycle 94 · Mixed repository coverage

The [mixed replay](navigation/NATIVE-0.9-94.md) needed JavaScript,
Bash and PowerShell beyond the priority cache. Adding them recovered
895 files across Synapse, pflag and Serilog. Keep full offline setup.
The parent retained a structural Go call during a compiler error.
The trusted nested module withheld verified evidence until repair.

## 0.9 cycle 93 · Offline grammar requirements

The [cache comparison](navigation/NATIVE-0.9-93.md) matched the full
cache on six source files with 6.79 MiB of pack binaries plus the C#
wheel. Keep the 171.80 MiB full cache for general offline setup.
Adding Java without its parser stopped the workspace watcher and
blocked both MCP tools until the parser was staged. The same session
then recovered the original C# handles and Java source.

## 0.9 cycle 92 · Managed Go SDK selection

The [installed comparison](navigation/NATIVE-0.9-92.md) verified
portable Go helpers with missing and stale GOROOT. An optional
host SDK record survived restart and reactivation. Invalid records
kept navigation structural. Fixed and unbound v1/v2 layouts retain
their previous behavior. Older servers still need a scoped GOROOT
when launching a portable helper.

## 0.9 cycle 91 · Offline delivery rehearsal

The [offline runs](navigation/NATIVE-0.9-91.md) installed 36 wheels
and 67 cached grammars outside the checkout. All five families
retained structural navigation without a grant and verified a call
with trusted tools and host prerequisites. The trimmed Go helper
needed an explicit GOROOT despite a positive doctor check.

## 0.9 cycle 90 · Offline Roslyn upgrades

The [Roslyn replay and rollout summary](navigation/NATIVE-0.9-90.md)
closed the five-family installation experiments. The helper reported
its version without the MSBuild host, but staging rejected the package.
Five checks after saves passed across activation and rollback. Trusted
analysis added five files under obj and preserved the restore assets.
The updater remains experimental.

## 0.9 cycle 89 · Offline Node tool upgrades

The [independent updates](navigation/NATIVE-0.9-89.md) preserved
the other family's selection through interruption and rollback.
TypeScript and Pyright shared Node. All 15 checks after edits
verified fresh calls. Keep each package and pointer independent.

## 0.9 cycle 88 · Offline Rust upgrades

The [Rust replay](navigation/NATIVE-0.9-88.md) validated the analyzer
and decoder together on a generated Cargo workspace. Both interruptions
left v1 usable. Five edit checks passed through activation and rollback.
Without trust, current source remained readable but the structural
graph missed the cross-crate call. Keep both installations intact.

## 0.9 cycle 87 · Go upgrade compatibility

The [upgrade comparison](navigation/NATIVE-0.9-87.md) found that
the current server accepts v2 but ignores its SDK record. Passing
the approved GOROOT to that process restored verified edits in all
four portable v2 controls. The candidate kept verified paths on v2
and v3. Upgrade readers before using v3. Managed v1 without a record
needs a staged transition. Keep the experiment outside the package.

## 0.9 cycle 86 · Third Go helper update

The [installed replay](navigation/NATIVE-0.9-86.md) retained both
open sessions across a third installation and recovered from two
interrupted updates. All four sessions verified an edit after rollback.
The cycle 85 reader stayed structural on v3. Retain old directories
until all their readers exit and test mixed installations next.

## 0.9 cycle 85 · Go SDK selection for portable helpers

The [independent launches](navigation/NATIVE-0.9-85.md) reproduced
three package failures in six controls. With an approved SDK recorded
per helper, all three trimmed launches verified edits. Five unusable
records kept structural access and accurate diagnostics. Retain the
experiment outside the packaged server pending migration checks.

## 0.9 cycle 84 · Offline Go helper installation

The [offline replay](navigation/NATIVE-0.9-84.md) preserved the selected
helper through two interrupted updates and rollback. Both directories
can still serve live sessions. Refuse to overwrite either with a third
build. A trimmed helper passed its version check but needed a working
SDK location to load packages. Keep staging experimental.

## 0.9 cycle 83 · Navigation diagnostics

The [installed replay](navigation/NATIVE-0.9-83.md) distinguished
structural navigation from support for verified call paths in the
existing doctor check. Both remained healthy. The normal session
still requires explicit workspace trust and separately installed tools.

## 0.9 cycle 82 · Installation and upgrade baseline

The [Codex replay](navigation/NATIVE-0.9-82.md) preserved configuration,
guidance and the indexed Go file across local package replacement.
A trusted session with the helper verified calls after a restart.
Doctor returned the same successful checks with the helper absent.

## 0.9 cycle 81 · C# refresh on Serilog

The [paired replay](navigation/NATIVE-0.9-81.md) kept updated source
readable and rejected superseded paths. Delaying the retry saved no
launches on two overlapping saves. Keep the current scheduler and
return to installation and upgrade work across languages.

## 0.9 cycle 80 · C# refresh coalescing

The [installed comparison](navigation/NATIVE-0.9-80.md) reduced
repeated Roslyn launches in both layouts. The final path could take
longer to return. Retain the current monitor pending a larger project
check. Keep immediate withdrawal and both output directories.

## Following · Other languages

Follow the [proposed release scope](ROADMAP.md#proposed-090-language-scope).
Finish the five current language families first. Evaluate Java, Kotlin
and Swift separately for possible inclusion or a 0.9.x follow-up.

Keep project references and broader package boundaries queued separately.
For each language, establish build and dependency scope, compare fixed
positives and negatives against an independent reference, then test
freshness, failure and recovery through the packaged server. Keep
structural navigation for unsupported cases.
Retire custom resolution only where the replacement has been verified.
Tool distribution, updates and mixed-language workspaces still need a
separate design before general availability.

Further Rust build validation, C# input tracking and Go coverage
remain queued. For TypeScript keep linked packages, larger inventories,
session growth beyond the byte cap and non-POSIX layouts separate.
Finish the architecture before tuning CPU, memory, caching or scheduling. Track
save-to-source and save-to-semantic-evidence separately. Retain the
100–300 ms structural target on the event path. Python hosts 0.9.

## Queued · Why paths fail in Go

Use these cases as acceptance tests for a Go backend on track 6
and for agent recovery on track 9. Separate retrieval mistakes from missing graph evidence
before testing response hints. Use Go on v0.8.0 and the
[earlier failure split](navigation/MISSES56.md), [gap analysis](navigation/GAPS57.md)
and [receiver study](navigation/RECEIVERS58.md) as historical comparisons.

The [fixed replay](navigation/NATIVE-0.9-21.md) separated missing
structural edges from retrieval on three modules. Retain the full
ordered sample and the separate breakdown outside examples. [Cycle 114](navigation/NATIVE-0.9-114.md) extended the replay to
52 more production callers and checked free starts. Keep source
evidence separate from verified paths. Broader cost savings remain
unmeasured.

Keep F queued for clients with verified duplicate delivery. Test D only
on demonstrated recovery gaps. Preserve the [other directions](#other-directions),
including Git review, watcher scheduling, warm reads and context reuse.

## 0.9 cycle 79 · C# refresh during builds

The [build replay](navigation/NATIVE-0.9-79.md) recovered after
rebuilds and output bursts. Repeated writes cancelled work even
without navigation requests. Flags in both bin and obj changed the
compiled overload, so neither directory is safe to exclude wholesale.

## 0.9 cycle 78 · Conditional C# build inputs

The [conditional replay](navigation/NATIVE-0.9-78.md) reproduced four
stale overloads in ordinary and nested projects. Including directory
membership in the local snapshot corrected all four. An unrelated
flag now triggers refresh too. Check availability during real builds.

## 0.9 cycle 77 · Nested C# project references

The [reference replay](navigation/NATIVE-0.9-77.md) followed a call
into a sibling library. Creating an optional import switched the target
without editing any previously evaluated file. Retain the broad input
capture and check the limits of its filename filters.

## 0.9 cycle 76 · Nested C# entry project

The [research selector](navigation/NATIVE-0.9-76.md) tracked all four
shared settings changes and excluded a sibling with identical names.
A sibling-only edit still invalidated the selected build. Check a real
project dependency before changing what the monitor captures.

## 0.9 cycle 75 · Inherited C# build inputs

The [overload replay](navigation/NATIVE-0.9-75.md) reproduced stale
paths after eight parent file changes. The installed guard withheld
both overloads with parent settings present and recovered after removal.
All eight project-local changes still selected the compiled overload.

## 0.9 cycle 74 · Five-family regression check

The [fresh wheel](navigation/NATIVE-0.9-74.md) matched all 146 ordered
cases under fixed and independent tool selection. Verified paths hit
131/136 positive pairs. All five families exposed edited source and
withheld the old path during a forced pause, then recovered. Project
selection and external inputs remain release risks.

## 0.9 cycle 73 · Python re-export reassignment

The [installed comparison](navigation/NATIVE-0.9-73.md) avoided two
incorrect destinations and withheld one valid path through a conditional
assignment. Reads and writes through a different module retained the
original paths. All 18 diagnostic repairs restored the independent
calls. The whole-project diagnostic policy stays in place.

## 0.9 cycle 72 · Python diagnostic isolation

The [research filter](navigation/NATIVE-0.9-72.md) retained 42 of 54
site queries across 18 faulty snapshots. CPython confirmed 39, called
another function twice and could not import one caller. Keep the
project-wide check. All 18 repairs restored the installed paths.
A package initializer also changed the runtime target with no
diagnostics, while the static path still led to the original function.

## 0.9 cycle 71 · Python analysis scope

The [Pyright replay](navigation/NATIVE-0.9-71.md) verified internal
calls in both copies of a module even when only one directory remained
in `extraPaths`. The client followed the same import as isolated CPython.
An error in a separate, unimported file withdrew every verified path.
Repair restored the paths in a fresh generation. Python keeps file
membership unknown.

## 0.9 cycle 70 · Rust build membership

The [Rust replay](navigation/NATIVE-0.9-70.md) found a compiled
`include!` file absent from SCIP. An executable linked against the
library called its function successfully. Rust keeps file membership
unknown. The installed server still followed a feature change and
withdrew stale paths on invalid configuration.

## 0.9 cycle 69 · TypeScript and TSX program membership

The [TypeScript replay](navigation/NATIVE-0.9-69.md) matched the
compiler's eight or nine local files across both capture paths.
Editing only an import switched an unchanged TSX caller from
`outside-build` to `found` and back. Selected misses, structural
reads and older helpers retained their behavior. The Go and C#
controls passed.

## 0.9 cycle 68 · C# build membership

The [updated Roslyn helper](navigation/NATIVE-0.9-68.md) matched the
MSBuild Compile items in both states of a two-project fixture. A
project-only edit brought an excluded caller into the graph and back
out. Conditional declarations in a selected document remained ordinary
misses. The old helper retained its previous behavior. All 16 Serilog
and 50 UUID outcomes matched.

## 0.9 cycle 67 · Go path coverage and retries

The [installed Go check](navigation/NATIVE-0.9-67.md) reports
`outside-build` and the excluded roles. A bounded client retrying
unavailable or stale paths stopped after one request instead of six.
Both policies recovered during startup and refresh. The 50 UUID
outcomes and ten normalized control responses remained unchanged.

## 0.9 cycle 66 · Go build membership

A [research patch](navigation/NATIVE-0.9-66.md) retained the files
selected by Go in each published call batch. It identified all seven
out-of-build requests, preserved ten control responses after generation
normalization and matched all 50 UUID outcomes. An unavailable status
alone can trigger repeated polling in the existing research clients.

## 0.9 cycle 65 · Mixed workspace boundaries

The [installed replay](navigation/NATIVE-0.9-65.md) kept parent and
ambiguous roots structural. Three separately trusted projects verified
their own calls across edits. A nested Go module exposed a coverage
gap. The outer session returned identical bytes for a real call in
the excluded module and a missing reverse call in the selected build.
An edit in the excluded module also rebuilt the outer generation.

## 0.9 cycle 64 · Installed selection for all five families

The [installed selector](navigation/NATIVE-0.9-64.md) now supports all
five families. It checks the managed Roslyn build host before launch.
The fixed layout retained all 158 comparison rows. Managed paths
survived both edits and rollback. Staging remains a host responsibility.

## 0.9 cycle 63 · Remaining tool families

The [research launcher](navigation/NATIVE-0.9-63.md) verified all
twelve paths after edits across six running sessions. The Roslyn
version probe accepted an installation missing the .NET MSBuild host.
Checking that file first preserved structural navigation. Production
still uses fixed paths for Go, C# and Python.

## 0.9 cycle 62 · Installed family selection

The [installed wheel](navigation/NATIVE-0.9-62.md) selected managed
Rust and TypeScript tools once at startup. Both ordinary and observed
runs passed ten checks after edits. The fixed layout matched all 158
control rows. Staging and activation remain in the offline harness.

## 0.9 cycle 61 · Independent tool activation

The [split store](navigation/NATIVE-0.9-61.md) let Rust activate
despite a rejected TypeScript package and let TypeScript activate
despite an incomplete Rust set. Existing sessions retained their
tools through both rollbacks. Missing pointers used the fixed layout.
Invalid selections kept structural source available. The selector
still lives in the research launcher.

## 0.9 cycle 60 · Versioned tool activation

The [installed replay](navigation/NATIVE-0.9-60.md) verified the
original paths after edits in two sessions following activation and
three following rollback, for both Rust and TSX. The host retained
both installations. A bad active pointer left source available.
The installed selector still uses fixed paths.

## 0.9 cycle 59 · Tool identity at launch

The [launch replay](navigation/NATIVE-0.9-59.md) observed both
replacement tools running after a final file check. The monitor
withheld their paths. Tracking only the entry file missed changes
to the runtime launcher, decoder, driver and compiler library.
Use stable directories per session and check activation separately.

## 0.9 cycle 58 · Tool replacement during a session

The [live replay](navigation/NATIVE-0.9-58.md) observed two Rust
executable identities in one generation. TS accepted a completed
batch, then rejected the next job with an incompatible compiler.
Keep managed upgrades in separate versioned directories and retain
old files until their users exit. The entry-file check remains a prototype.

## 0.9 cycle 57 · Host tool discovery

The [research launcher](navigation/NATIVE-0.9-57.md) reused compatible
tools from approved directories. All 64 Rust and TypeScript case scores
matched the fixed layout. The default installation still uses fixed
paths. Neither host default supplied a usable candidate here.

## 0.9 cycle 56 · Host provisioning

The [offline replay](navigation/NATIVE-0.9-56.md) recovered all five
families after controlled helper replacement and restart. Keep acquisition
separate from trust. The [idle experiment](navigation/NATIVE-0.9-56.md#language-service-after-idle-eviction)
favored Language Service reuse on repeated edits. Queue concurrent
root memory limits before considering rollout for complete captures.

## 0.9 cycle 55 · Installed backend readiness

The [installed replay](navigation/NATIVE-0.9-55.md) matched all 158
cycle 51 rows. Each family recovered after an invalid edit. Only two
original layouts selected a provider. The three-arm TypeScript test
isolated program reuse from process reuse. Keep fresh compilation in
the installed server pending memory and discovery checks.

## 0.9 cycle 54 · TypeScript compiler-selected inputs

The [discovery replay](navigation/NATIVE-0.9-54.md) found that old
declarations could still consume the read budget after a package
redirect. Clearing the service cache restored parity but retained
more heap than fresh compilation. Keep fresh discovery for large
projects and limit further reuse trials to complete captures.

## 0.9 cycle 53 · TypeScript worker lifetime

The [worker replay](navigation/NATIVE-0.9-53.md) compared one generation
at a time with fresh programs. Idle eviction preserved the published
path. A delayed result was discarded and a blocked process cancelled.
Keep the experiment separate from production until compiler-selected
inputs and worker memory are understood.

## 0.9 cycle 52 · TypeScript Language Service

The [offline comparison](navigation/NATIVE-0.9-52.md) matched all 51
reference results when the service invalidated module resolutions
on file membership or JSON changes. Versions alone left stale targets
and a failed lookup. The service reduced warm analysis time but
retained more heap. The shipping worker remains unchanged.

## 0.9 cycle 51 · TSX call evidence

The [installed replay](navigation/NATIVE-0.9-51.md) verified ordinary
calls between TS and TSX in both capture modes. The Language Service
also returned definitions for a component tag and a callback value.
Keep call classification independent of definition lookup.

## 0.9 cycle 50 · Python package evidence

The [package probe](navigation/NATIVE-0.9-50.md) found identical Pyright
observations for two relative imports under a stub. CPython called
different functions. Keep the cycle 49 wheel and the two unverified
idna sites until the analyzer identifies the module for each binding.

## 0.9 cycle 49 · Python import evidence

The [import replay](navigation/NATIVE-0.9-49.md) kept a local alias
chain while withholding calls that pass through an external package.
The host environment still needs to remain stable. Pyright supplied
no module definition at the bare relative prefix in idna's cli.py.

## 0.9 cycle 48 · Python environment selection

The [installed comparison](navigation/NATIVE-0.9-48.md) isolated
two host interpreters over one project. External package changes
escaped the live snapshot. An inconsistent stub changed Pyright's
local destination even in a fresh session. Keep project environments
structural and use the cycle 46 wheel as the pinned control.

## 0.9 cycle 47 · C# target framework selection

The [two-target replay](navigation/NATIVE-0.9-47.md) selected different
overloads at one site and omitted a call in one build. The restore
inventory stayed identical. Keep automatic selection limited to one
restored and evaluated target until a trusted host identifies the active
build and signals changes. Retain the cycle 46 wheel and helper.

## 0.9 cycle 46 · C# conditional signatures

The [single-target replay](navigation/NATIVE-0.9-46.md) recovered
the two MessageTemplateProcessor and eleven PropertyBinder sites.
The installed server followed the active signature and overload
through two configuration edits. Use the updated Roslyn helper for
future runs. Multi-target selection remains separate.

## 0.9 cycle 45 · Rust trait evidence

The [memchr comparison](navigation/NATIVE-0.9-45.md) separated 206
trait declarations from 53 implementation candidates and 17 conflicting
exports. Neither a matching declaration nor an implementation candidate
proves runtime dispatch. Keep the 37 macro arguments and one coordinate
disagreement separate.

## 0.9 cycle 44 · Rust toolchain coverage

The [offline comparison](navigation/NATIVE-0.9-44.md) recovered four
memchr sites with rust-src and six matchit sites with complete metadata.
All 88 historical routes worked even with missing sources. Keep the
offline check in host provisioning and accept individually verified
calls when the toolchain is incomplete.

## 0.9 cycle 43 · Rust call sites in matchit

The [offline replay](navigation/NATIVE-0.9-43.md) matched the original
76/82 sites and reproduced the same omissions by withholding one
registry entry needed for the standard library. The prepared host
reached 82/82 without changing the adapter. All 46 pairs survived
in every run. Keep both cache states for comparisons.

## 0.9 cycle 42 · Installed TypeScript discovery trial

The [installed replay](navigation/NATIVE-0.9-42.md) verified six
generations on a trusted POSIX dependency tree above 8 MiB. The
bundler fixture passed through both the original and selective paths.
Discovery requires the updated external helper. Missing capability
leaves larger projects structural. Closing the stdio session stopped
a blocked discovery child.

## 0.9 cycle 41 · TypeScript discovery without fixture assumptions

The [compiler replay](navigation/NATIVE-0.9-41.md) reused the installed
helper and verified a second project with bundler resolution. A failed
read held the graph unavailable across ten requests without retrying.
Repair restored the path. Discovery remains in research. Installed
calls and startup replies kept their existing format.

## 0.9 cycle 40 · Bounded TypeScript project membership

The [background replay](navigation/NATIVE-0.9-40.md) checked 202
entries and read seven files on the larger dependency tree. Seven
generations recovered without filesystem events. The inventory caught
the nested configuration missed in cycle 39. The probe still assumes
a specific fixture and skips unused invalid bytes. Installed behavior
is unchanged.

## 0.9 cycle 39 · Compiler inputs for larger TypeScript projects

The [offline probe](navigation/NATIVE-0.9-39.md) reproduced eleven
compiler states. Four additions changed selection or diagnostics
while all previously read bytes stayed identical. The root package
boundary and nested project check require separate attention.
The monitor rejected a late result and recovered on restoration.
The installed selector and its limits are unchanged.

## 0.9 cycle 38 · TypeScript dependency layouts

The [installed replay](navigation/NATIVE-0.9-38.md) verified local
paths with an unused and then imported npm package. Eleven published
generations covered package metadata, declarations and nearer packages.
A missing dependency, missing transitive declaration and external link
withdrew evidence while the structural peer stayed available.
The complete small tree must fit the existing limits. Use the updated
TypeScript helper with the cycle 38 wheel.

## 0.9 cycle 37 · TypeScript member calls

The [execution replay](navigation/NATIVE-0.9-37.md) changed the
method bodies reached at all six labelled sites in sourcemap-codec.
TypeScript still selected the original declarations and returned
one implementation per site. Keep all five pairs outside verified
paths. Ordinary and namespace calls survived three generations.
The five-language comparison stayed at 131/136.

## 0.9 cycle 36 · C# constructor calls

The [installed Roslyn replay](navigation/NATIVE-0.9-36.md) recovered
ParsePropertyToken to TextToken in Serilog. Changing the argument
type switched overloads and two compiler errors withdrew evidence.
The fixed comparison reached 131/136 verified pairs and retained all
75 structural positives. Five TypeScript member pairs remain open.

## 0.9 cycle 35 · Python method callers

The [installed replay](navigation/NATIVE-0.9-35.md) recovered four
bare calls from methods in idna. CPython confirmed the same sites.
Python reached 14/14 and the five prepared roots reached 130/136.
All ten exclusions stayed out. Targets remain module functions.
A broken import withheld verified paths while a structural peer
continued reading the method.

## 0.9 cycle 34 · Coverage across five languages

The [fixed replay](navigation/NATIVE-0.9-34.md) selected two of five
original roots and all five prepared roots. Verified paths recovered
56 direct pairs and lost five against the structural arm of the same
wheel. Both missed five TypeScript member pairs. All ten exclusions
stayed out. Four losses were ordinary function calls from Python
methods. The other was a C# constructor.

## 0.9 cycle 33 · Trusted Python projects

The [installed Python replay](navigation/NATIVE-0.9-33.md) verified
a two-hop path in idna and its updated call site after an edit.
Eight fixture generations covered package re-exports, search paths,
stub changes and recovery. Closing a client stopped its worker while
a structural peer continued to serve the same root. Selection remains
limited to self-contained projects with a matching host interpreter.

## 0.9 cycle 32 · Python call evidence

The [Pyright replay](navigation/NATIVE-0.9-32.md) verified a two-hop
path through a package re-export and an overload body. CPython confirmed
the three runtime selections. Stub-only changes withdrew and restored a
direct path. The probe rejected a failed import and a late answer.
The experiment uses a captured local project and a stable external
interpreter. Python project selection remains explicit.

## 0.9 cycle 31 · Trusted TypeScript projects

The [wheel replay](navigation/NATIVE-0.9-31.md) verified a cross-file
path in sourcemap-codec from an empty index and 12 generations on a
fixture. The installed server tracked conditional imports, inherited
configuration, additions and removals. Unsupported projects stayed
structural at startup. Mid-session failures withdrew paths until recovery.
This first scope requires one self-contained project and external tools.

## 0.9 cycle 30 · TypeScript call evidence

The [explicit compiler replay](navigation/NATIVE-0.9-30.md) verified
physical sites and implementation handles in seven generations. Changes
to a barrel, inherited config and package imports each redirected the
same caller. Failed loads and late results supplied no stale route.
Instance dispatch, registration candidates and external calls remain
outside the direct graph.

## 0.9 cycle 29 · Trusted C# projects

The [installed C# replay](navigation/NATIVE-0.9-29.md) verified a
two-hop Serilog path and automatic recovery across local dependency,
document and import changes. Missing restore assets withdrew evidence
without invoking restore. Editing during evaluation and closing the
client cancelled the respective worker groups. The scope is a single
restored SDK entry project and one framework in Debug.

## 0.9 cycle 28 · Roslyn call evidence

The [project replay](navigation/NATIVE-0.9-28.md) verified physical
call sites, overloads and a two-hop cross-project path. Editing only
the library factory or an imported property changed the selected
method. The old graph disappeared before replacement. The helper
rejected an ambiguous compilation and the watcher discarded a late
answer. Selection and build description refresh remain explicit.

## 0.9 cycle 27 · Trusted Rust workspaces

The [installed Rust replay](navigation/NATIVE-0.9-27.md) verified
matchit from an empty index and switched cross-crate paths after
editing only a manifest. Broken locks and invalid features withheld
paths until correction. Source stayed available while the analyzer
worked. Track the seconds needed for Rust path refresh separately
from the structural target.

## 0.9 cycle 26 · Trusted Go modules

The [wheel replay](navigation/NATIVE-0.9-26.md) verified a cold path
in google/uuid and a fresh generation after changing only go.mod.
Two simultaneous clients retained distinct evidence on the same root.
A broken build withdrew paths until correction. The host supplies trust
and a separately installed local tool. The ordinary handshake and both
tool schemas stayed unchanged.

## 0.9 cycle 25 · Backend paths over stdio

[Two independent clients](navigation/NATIVE-0.9-25.md) reproduced the
Rust and Go routes in separate server processes. An invalid Go factory
withdrew the graph until repair. A disconnect during Rust analysis
removed the observed child group. The structural client kept its shared
watcher and saw subsequent edits. A new Rust server recovered the route.

## 0.9 cycle 24 · Explicit backend paths through MCP

[In-memory MCP sessions](navigation/NATIVE-0.9-24.md) verified real
Go and Rust routes with the same two public tool schemas. A server can
borrow one explicitly scoped workspace. Pending or superseded answers
withhold paths. The ordinary structural client and shared watcher
remained available.

## 0.9 cycle 23 · Rust workspace features

The [forwarded feature replay](navigation/NATIVE-0.9-23.md) followed
both compiler-selected paths without source edits. A nonexistent
feature previously allowed a partial default graph. The producer
now checks non-default feature requests with offline Cargo metadata
before export. A rejected selection withdraws the generation.

## 0.9 cycle 22 · Roslyn project inputs

[Local MSBuild imports](navigation/NATIVE-0.9-22.md) now participate
in the snapshot. Changing one transitive props file switched the
compiler-selected declaration. Deletion and a late reply withheld
stale evidence. The caller still refreshes the build description
explicitly when the evaluated settings change.

## 0.9 cycle 21 · Go path replay

The [independent labels](navigation/NATIVE-0.9-21.md) confirmed 773/1,122
paths on v0.8.0 and 1,122/1,122 with the internal Go provider. Both
rejected all 31 controls. Example callers accounted for 330 of the
349 gains. Outside examples the provider verified 19 additional paths
at 1.8% higher reply cost than release compact fallback.

## 0.9 cycle 20 · Go dependency coverage

[Offline imports and replacements](navigation/NATIVE-0.9-20.md).
Standard library and cached module imports preserved five local calls.
Three external sites contributed no edges. Editing a replacement changed
the selected method without changing the caller. A separate uuid smoke
check bound all 52 emitted static calls. See the cycle 21 replay above.

## 0.9 cycle 19 · Go package evidence

[Go compiler and watcher](navigation/NATIVE-0.9-19.md). The host verified
six static calls and kept one interface declaration separate. Matching
the exact declaration span resolved a package and function both named
main. The two factory changes took 54–65 ms to reach structural source
and 106–136 ms to confirm both paths. External imports remain a gap.

## 0.9 cycle 18 · Roslyn project context

[Project reference and build switch](navigation/NATIVE-0.9-18.md).
Roslyn selected the same overloads as the SDK compiler across a factory
edit and conditional build. A missing reference withdrew the answer,
then restoration recovered it. Explicit loading took 1.37–1.48 s.
The input inventory still needs caller invalidation for external changes.

## 0.9 cycle 17 · Direct Roslyn point queries

[Explicit C# producer](navigation/NATIVE-0.9-17.md). An edit to the
factory alone changed the selected integer overload's declaring type.
The string overload stayed fixed. Two runs saw new source in 55–190 ms
and the fresh target in 218–277 ms on the two-file control. A late
response was rejected. No candidate or alternative became a path hop.

## 0.9 cycle 16 · Rust refresh after an ordinary save

[Real watcher and producer](navigation/NATIVE-0.9-16.md). A completed
export now waits for current indexed Rust inputs. A deliberately late
writer recovered after one save and one producer job. In three ordinary
saves source appeared in 91–96 ms and the verified path in 4.58–5.38 s.
All eight fixed replay files matched cycle 15. A stalled writer can
still leave the generation waiting until cancellation.

## 0.9 cycle 15 · Explicit Rust producer

[Packaged producer and replay](navigation/NATIVE-0.9-15.md). A local
producer derives candidate positions from the index. The wheel replay
covered 33 memchr files and 10 matchit files, preserving the original
88 paths and both transitions. A missing analyzer left the structural
watcher operational. External inputs and tool paths remain explicit.

## 0.9 cycle 14 · Internal path inspection with live evidence

[Live replay](navigation/NATIVE-0.9-14.md). The internal reader verified
all 88 original routes and reproduced both transitions without writing
provider edges to SQLite. Mid-read dependency and build changes withdrew
the entire result. Provider startup remains explicit and experimental.

## 0.9 cycle 13 · Rust path replay

[Fixed path replay](navigation/NATIVE-0.9-13.md). On two crates and 88
known positive pairs the provider graph verified all 205 returned hops.
The structural index found two paths. A source edit removed four routes.
Switching targets restored those four and excluded four others. Mixed
generations were rejected. The replay is offline and uses private copies.

## 0.9 cycle 12 · Rust build membership at the use site

[Selected calls and edit replay](navigation/NATIVE-0.9-12.md). Under
explicit build settings, rust-analyzer matched both ends of 11 active
calls and identified six inactive uses across five crates. Two pending
results were superseded by target or feature switches. On three saves,
source was visible after 65–94 ms and verified calls after 4.8–7.5 s
with fresh processes. No provider edge enters ordinary navigation.

## 0.9 cycle 11 · Refresh semantic evidence after edits

[Implementation and replay](navigation/NATIVE-0.9-11.md). The explicit
host invalidates outdated batches and refreshes in the background.
Three saves on a small Rust project exposed source after 62–90 ms and
current rust-analyzer evidence after 1.80–2.02 s. Source replies matched
the disabled run and the final clean build. Public activation and
external dependency discovery remain open.

## 0.9 cycle 10 · Backend contract and Rust import

[Implementation and checks](navigation/NATIVE-0.9-10.md). A local
rust-analyzer export opened 12 selected locations across five crates
through bounded internal inspection. All carried unverified activity.
The Roslyn point control used the same contract. A real shared watcher
updated source while the provider lagged. The host still supplies the
generation. No automatic provider execution or MCP change.

## 0.9 cycle 9 · Native semantic backends

[Results, scripts and reproduction](navigation/NATIVE-0.9-09.md).
Of 1,073 previously unscored Rust proposals, only three matched the
default library. The owner-checked union recovered 1,226 verified
paths versus 19, with three unsupported answers in one inactive branch.
Four paired tasks cost fewer tokens but lost one exact citation.
Direct Roslyn queries recovered after a factory edit. Keep the candidate
offline. Preserve the [type-at-use comparison](navigation/SEMANTIC-BACKENDS.md)
as the structural control for point queries.

## 0.9 cycle 8 · Valid compact requests

[Result](benchmarks/GUIDANCE08.md) · Keep the v0.8.0 description.
Both arms returned all requested evidence in 20/20 useful compact
batches and passed 32/32 tasks. C avoided one rejection. Its setup
cost exceeded the failed exchange and both models reversed direction
on free starts. Check full receipt of each show before grading
future instruction experiments.

## 0.9 cycle 7 · When to stop

[Result](benchmarks/GUIDANCE07.md) · Keep the v0.8.0 global snippet.
Both arms passed 24/24 tasks. On the solved UUID control B avoided
eight calls. Free starts still took 33 calls per arm and cost 0.90%
less overall, with opposite model and block directions. Check the
stopping rule on held-out contexts before reconsidering it.

## 0.9 cycle 6 · Warm navigation and freshness

[Result](engine/PROFILE-0.9-06.md) · All 162 replies matched. Omitting
unnecessary SQL escaping helped in five of six pairs but lost in a
separate series. Keep the patch offline. Native events cut mixed-root
median visibility from 1,682 to 104 ms on macOS, with about 11% of
one core during writes. Keep polling as the default.

## 0.9 cycle 5 · Known usage or contiguous reading

[Result](benchmarks/GUIDANCE05.md) · Keep the original inspect
description. Both arms used line on 16/16 eligible tasks. Both passed
24/24 answers and 68/68 sites. Free starts cost 0.71% less with C but
the direction reversed across blocks. Overall cost rose 3.50%.
Five compact attempts incorrectly used source focus. Test that
constraint separately after engine profiling.

## 0.9 cycle 4 · Guidance delivery and safe upgrades

[Result](GUIDANCE-0.9-04.md) · Of 74 supported adapter copies, 58 were
stale after switching from v0.7.0. All v0.8.0 copies were current.
The CLI now protects edited sections and checks dedicated files before
replacement. The Codex prompt probe exposed both snippets and a skill
listing. Live tool delivery and adoption remain separate questions.

## 0.9 cycle 3 · Wait only after checkout drift

[Result](navigation/DIFF-0.9-03.md) · Moving the wait to retry sped up
quiet requests. Retries rose from 18 to 32 and final answers fell from
36/48 to 33/48.
Keep Git review offline.

### Original question

[0.9 cycle 2](navigation/DIFF82.md) improved final answer counts during
short bursts, but waiting on every request delayed quiet answers.
Move the quiet check to the single retry after an explicit checkout
change. Compare with waiting before the first launch, keeping the
same wait duration, cap, worker, two-attempt limit and deadline.
Reuse the [paired test](navigation/test_review82.py). Score superseded
answers separately, include long bursts and cancellation, and require
clean-build parity. Keep Git review offline.

## 0.9 cycle 2 · Original experiment

On Linux every active [0.9 cycle 1](navigation/DIFF81.md) trial needed a
second worker. Compare immediate startup with waiting for a short quiet
period before starting the same reuse-capable worker. Give both arms
the same bounded retry policy and no knowledge of the final edit time.
Measure delay from the request and from the last edit, including quiet
requests, long bursts and cancellation. Keep clean-build parity, host
checks and explicit rejection on drift. Leave the tool offline.

## 0.9 cycle 1 · Original experiment

**Question.** On Linux without copy-on-write cloning, when is reusing
the live index faster than rebuilding a private review index? Does
either approach delay updates or return stale evidence?

- [Git review](navigation/DIFF50.md) is a standalone research server.
  It maps staged, unstaged and visible untracked changes to declarations,
  opens both sides and follows test paths. It has no production MCP entry.
  Use a disposable trusted Git fixture. Start with
  [the worker](navigation/review_worker.py) and
  [the checkpoint probe](navigation/test_review58.py).
- [Quiet reuse](navigation/DIFF57.md) helped on APFS. Under sustained
  writes [ordinary copies](navigation/DIFF58.md) verified **0/24**.
  Limiting staged bytes reduced copying by 59%. The open case is
  intermittent edits on a real non-cloning filesystem.
- First reproduce quiet and continuous writes. Add spaced edits, compare
  the current worker with a forced private rebuild on the same input,
  and record actual clone support. Include WAL checkpoints, a growing
  WAL, cancellation and a first writer switching journal modes.
- Report time to the first useful answer, CPU, peak memory, bytes staged,
  accepted copies, writer delay and cleanup. Compare changed lines and
  direct and indirect test witnesses with a clean build for the same
  snapshot. On drift require rejection or refresh. Check the original
  database and watcher after every run. Do not treat an omitted path
  as evidence of no affected tests.
- Keep this offline if accuracy, cleanup or writer isolation is uncertain.
  If copying fails or costs more, test a direct rebuild under contention.
  [Review paging](navigation/DIFF42.md) and [accuracy](navigation/DIFF44.md)
  are separate evidence. Windows cleanup and test recall remain open.

## Other directions

These cover the [nine active tracks](ROADMAP.md#active-backlog--agent-navigation-and-engine-performance)
including the original engine, context and navigation ideas. Pick one variable
at a time.

| Area | Shipped or measured | Open test |
| --- | --- | --- |
| Engine · 1 | [Warm v0.8.0 profile](engine/PROFILE-0.9-06.md), [grouped counts](engine/PROFILE58.md), [ranking](benchmarks/TRIAL75.md#ranking-cost) | Reduce literal comparisons while preserving exact counts and repair checks. For internal speedups require byte parity, CPU, p50/p95 and disk/write costs. [Cold indexing](ROADMAP.md#e-engine-performance) remains separate. |
| Watch · 2, 7 | [Shared automatic host](../docs/installation.md#shared-automatic-watcher) on macOS/Linux. Native events are opt-in. [Stress history](engine/CYCLE39.md) | Extend the [macOS comparison](engine/PROFILE-0.9-06.md#shared-watcher) to Linux, longer idle periods and busy-root visibility. Track edit-to-visible latency, idle CPU, memory, starvation, missed notifications and clean rebuild parity. |
| Git review · 3, 4 | [Retry timing](navigation/DIFF-0.9-03.md) | Validate on real edit traces. Check writer isolation, test recall and Windows cleanup. |
| Git branches · 8 | [Branch snapshots and worktrees](../docs/installation.md#worktrees-branch-switches-and-index-cleanup) already ship. Each worktree has its own index. | Test narrower reconciliation against a full crawl with untracked files, staged changes, ignored paths, rebases, conflicts and deleted worktrees. |
| Graph · 6 | [Compiler paths](navigation/FLOWS55.md) and [failure breakdown](navigation/MISSES56.md) separate missing edges from selection and traversal. | Use [C#](navigation/CS58.md), [Go and Rust](navigation/RECEIVERS58.md) as backend regression cases on independent projects with negative controls. Preserve counterexamples. Use [pinned slices](benchmarks/PRIMARY.md) for C, C#, Go and Rust alongside Python and TS. Broader language sweeps can follow. |
| Context · 5 | [Token ledger](TOKEN_SAVINGS.md) separates reply cost from interaction cost. The 25–35% task-input target is still open. | Measure repeated evidence across turns including new request fields, recovery after context loss, stale handles and displaced source. Keep a deterministic size limit. |
| Guidance · 9 | [Compact constraints](benchmarks/GUIDANCE08.md), [stopping](benchmarks/GUIDANCE07.md), [mode choice](benchmarks/GUIDANCE05.md) and [delivery](GUIDANCE-0.9-04.md) | Check placement, adoption and cost against v0.8.0, with free starts as the primary user workflow. |
| Evaluation | [Fixed paired protocol](benchmarks/CODEX_AB.md#fixed-paired-blocks) and [free starts](benchmarks/TRIAL79.md) | Grow a pinned 50–100 task suite across projects with held-out controls. Include wrong confident claims, exact sites, time to evidence, manual reads and calls. |

## Decisions worth carrying forward

- [0.8.0 navigation](../docs/tools.md) already includes line windows,
  Python snippets, call paths, TypeScript registration lookup, packed
  orientation and optional compact pairs/triples. The default profile
  still exposes two tools. Keep internal identities stable.
- [Go path replay](TOKEN_SAVINGS.md#go-paths-from-rc2-to-rc4) saved
  51.24% of reply tokens on a specific workload. [Combined navigation](benchmarks/TRIAL68.md)
  saved 10.54% of visible exchange against RC4. Do not add these rates.
- [Declaration hints](benchmarks/TRIAL78.md) saved 15.51% and 10.14% on
  targeted questions. [Free starts](benchmarks/TRIAL79.md) cost 1.97%
  and 6.22% more. Neither solver cited added rows. Keep hints offline.
  Repeated [orientation](navigation/ORIENT58.md) sometimes recovers
  essential handles. [Short numeric handles and filtered siblings](TOKEN_SAVINGS.md#other-proposals)
  failed identity or evidence checks.
- Use fixed numerical task order and alternating assignments, reversing
  the second block. No randomized scheduling. Compare one variable,
  judge blind before joining, and report Sol and Astra separately.
  The [A/B skill](../.agents/skills/ab-eval/SKILL.md) describes the runner.
  Historical transcripts, scratch databases and corpora under `.ai/`
  are local. Recreate inputs from pinned revisions before claiming replay.

Record the baseline, commands, outcome, limitations and next decision in
[ROADMAP.md](ROADMAP.md). Update [TOKEN_SAVINGS.md](TOKEN_SAVINGS.md) for
cost evidence. Keep raw runs and private paths out of commits.
