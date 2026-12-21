# Native semantic backends for 0.9 research

Independent feasibility study, 2026-12-14. Synapse v0.8.0 (`99a123c`)
on macOS arm64. This follows the [type-at-use study](SEMANTIC-BACKENDS.md).

**Start with a common evidence format and allow each adapter to choose
its transport.** Rust already has a batch exporter. C# has a compiler
API that can answer both batch and position questions. LSP remains a
useful adapter where it simplifies integration. Synapse owns local source
verification, handles, graph trust, ranking and bounded responses.

## Rust without a language server

Ran `rust-analyzer scip` directly, decoded its protobuf output and
matched reference ranges to Synapse declarations. Used the existing
[rustc 1.92 checker](../engine/rust50.py) as an independent comparison.
The score requires the correct **caller and static target** at the same
source position. It does not show runtime dispatch, path reachability,
or how many edges survive the agent's inspection budget.

| Corpus and subset | Eligible | Current trusted | Filtered SCIP candidate | Union with current |
| --- | ---: | ---: | ---: | ---: |
| Original 12 crates | 2,502 | 319 (12.7%) | 1,795 | 1,824 (72.9%) |
| Cross-file | 1,088 | 96 | 770 | 788 |
| Methods | 2,064 | 181 | 1,508 | 1,519 |
| Eight additional crates | 360 | 25 (6.9%) | 337 | 337 (93.6%) |
| Cross-file | 96 | 1 | 92 | 92 |
| Methods | 259 | 7 | 238 | 238 |

The first sample informed the filters. Rules were frozen for the
second sample. The original structural graph retained **29** matches
that the filtered export missed. The union is an offline opportunity
estimate. No imported edge entered the runtime.

| Crate | Eligible | Current | Union |
| --- | ---: | ---: | ---: |
| base64 0.22.1 | 91 | 16 | 72 |
| bytes 1.12.2 | 477 | 52 | 387 |
| hashbrown 0.17.2 | 672 | 61 | 380 |
| httparse 1.10.1 | 106 | 16 | 90 |
| httpdate 1.0.3 | 20 | 16 | 19 |
| itoa 1.0.19 | 12 | 0 | 5 |
| matchit 0.8.4 | 82 | 5 | 76 |
| memchr 2.8.3 | 671 | 88 | 550 |
| once_cell 1.21.4 | 109 | 1 | 69 |
| ryu 1.0.23 | 74 | 18 | 21 |
| slab 0.4.12 | 18 | 4 | 18 |
| smallvec 1.16.6 | 170 | 42 | 137 |
| **Additional crates** | | | |
| atomic-waker 1.1.2 | 2 | 2 | 2 |
| chunked_transfer 1.5.0 | 15 | 1 | 14 |
| foldhash 0.2.0 | 94 | 1 | 88 |
| log 0.4.35 | 49 | 1 | 48 |
| mime 0.3.18 | 47 | 14 | 45 |
| percent-encoding 2.3.2 | 8 | 4 | 8 |
| tinyvec 1.13.3 | 111 | 0 | 100 |
| version_check 0.9.5 | 34 | 2 | 32 |

### Where the naive join fails

On the original eligible sites a unique occurrence-to-definition join
with a mapped caller produced 2,358 proposals. Both endpoints matched at
2,285 sites. All 73 disagreements involved the target. A further 187
internal targets appeared on external controls.

- **Trait selection.** At 70 disagreements and all 187 control sites,
  the mapped declaration belonged to a trait implementation. A candidate
  implementation can be valuable when rustc's static endpoint is a trait
  item, including one defined outside the project. Give these facts
  separate roles. For the [blanket trait counterexample](RECEIVERS58.md#evidence-and-counterexample),
  a fresh binary returned 2 for `self.a.run()` and 1 for explicit
  `A::run(&mut b.a)`. The SCIP location for the first call correctly
  pointed to `impl<T> Trait for T`. The conservative scoring rule
  excludes that useful lead from static call evidence.
- **Configuration.** Three calls in bytes at `src/bytes.rs` lines
  1002, 1197 and 1274 led to the `#[cfg(miri)]` function at 1590.
  The comparison build selected `#[cfg(not(miri))]` at 1601.
  Even a single exported destination can be wrong for the chosen build.
- **Call syntax.** Fifteen other matches came through macro arguments.
  Normal occurrence ranges alone cannot show whether expansion calls,
  discards or transforms the argument. Keep the existing AST check.

The conservative filter removed the conflicts and 490 good matches
(475 conditional and 15 macro sites) on the first sample. All 1,795
remaining pairs agreed. None of the 2,859 original controls acquired
a selected pair. In the additional set, 31 raw proposals on controls
pointed to trait implementations. The filter retained 337 matching
pairs and zero proposals on 599 controls.

**The comparison has a coverage gap.** Independently enumerating matches
without a compiler-site filter yielded 2,721 candidate pairs on the first
corpus. Of these, 802 had no keyed compiler site and 124 lacked a
comparable source owner. The additional corpus had 484 proposals,
including 101 unkeyed and 46 without comparable owners. For example,
`once_cell/src/imp_std.rs:300` is inside `#[cfg(test)]` while the
comparison build excluded tests. These 1,073 unscored proposals prevent
a whole-graph precision claim. Check active callers as well as targets
before any promotion.

### Reproduction and limits

1. Use the [cycle 50 archives, compiler flags and comparison](../engine/RUST50.md#reproduce)
   with `--sites`. Use no extra feature flags on the additional crates.
   Run the same Synapse index on the original source roots. The original
   319 matches reproduce [cycle 55](../engine/RUST55.md). One attempted
   extra crate, utf8_iter 1.1.0, required utf_types and did not compile in
   this direct dependency-free setup. It contributed no sites.
2. Copy each crate's `src/` byte for byte to a separate directory.
   Retain package name, version and edition in a minimal Cargo manifest.
   Set `build=false`, `autotests=false`, library path `src/lib.rs`
   and declare the same selected features as empty features enabled
   by default. Run `CARGO_NET_OFFLINE=true rust-analyzer scip . --output index.scip`
   using rust-analyzer 1.92.0 and local rust-src. The first twelve
   commands took 1.68–2.75 seconds each, including process startup.
   These manifests approximate the comparison flags and omit real
   project dependencies, build scripts and macros from other crates.
   Standard library metadata fell back to `--no-deps` because rand was
   unavailable offline. Full Cargo workspace behavior remains open.
3. Decode with `@scip-code/scip` 0.10.0 and `@bufbuild/protobuf` 2.17.0.
   All documents used zero-based UTF-8 positions. Convert to one-based
   Synapse site keys. Scope local symbols to their document. Group by
   occurrence start and require one symbol and one distinct definition
   location. Nine exports reported duplicate symbol warnings. Preserve
   ambiguity. Match the definition token to one enclosing indexed
   function or method of that name with a preceding `fn` token.
4. Use the stored Synapse caller. Require a Rust AST call whose function
   is the identifier or its field, scoped or generic expression.
   Require a function name at the destination. Exclude trait impl
   targets and targets with a detected `cfg` or `cfg_attr` on their
   item or enclosing syntax in the same file. These syntactic filters
   are deliberately incomplete. They cannot establish build membership.
5. Score with the [existing prefix rule](../engine/rust50.py#L216) at
   each endpoint, keeping file, name, kind and end offset exact. Enumerate
   candidate sites again over all indexed references in the copied source
   tree to count unscored output.

The [rust-analyzer export command](https://github.com/rust-lang/rust-analyzer/blob/master/crates/rust-analyzer/src/cli/scip.rs)
is a practical starting point. The tested binary warns that subcommands
can change. Probe capabilities and record its version. The
[rustc compiler interface](https://rustc-dev-guide.rust-lang.org/rustc-driver/intro.html)
also changes with toolchains. Keep the pinned rustc checker for evaluation.
Consider a native rust-analyzer library adapter if point queries or
configuration fidelity justify maintaining a Rust binary.

## C# through Roslyn

The repository already has a [Roslyn checker](../engine/roslyn49.cs#L96)
and an [SDK reference project](compilers/Audit.csproj). A two-file
in-memory compilation with .NET SDK 11.0.100 used
`SemanticModel.GetTypeInfo(receiver)` and
`SemanticModel.GetSymbolInfo(invocation)` directly. Both methods mapped
to declarations in the other file.

| Expression | Static type | Selected declaration |
| --- | --- | --- |
| `var a = Factories.Create()` then `a.Run(1)` | IService | IService.Run(int) |
| `var b = Factories.Id(new Service())` then `b.Run("ok")` | Service | Service.Run(string) |

`Create` returns the interface and constructs `Service`. The generic
identity returns its argument. Both expressions eventually use a Service
object. A single target field would conflate the interface contract and
the implementation. For an actual solution, load project references,
defines, target framework, generated sources and options through
[Roslyn Workspaces](https://learn.microsoft.com/en-us/dotnet/csharp/roslyn-sdk/work-with-workspace).
The experiment covered direct compiler access only. Measure project
loading separately before choosing a service lifetime.

## Draft adapter contract

Start with two capabilities. Support either independently. A batch
producer can write a standard SCIP artifact. A native helper can supply
facts at selected positions by a local request. A language server can
supply the same subset where available. No standalone Synapse daemon or
additional agent-facing tool is required for the experiment.

| Concern | Minimal contract |
| --- | --- |
| Snapshot | Project root and subproject, source hashes, build configuration identity, provider and version. Track dependency or project generation across edits. |
| Batch | Accept one local artifact with a matching snapshot manifest. Preserve original occurrence ranges and provider identities until validation. |
| Query | One or more file positions in a known snapshot, requesting static type, declaration, implementation candidates or selected overload. |
| Location | Project-relative path with half-open UTF-8 byte offsets. Each adapter converts its own coordinate system. Distinguish external locations. |
| Evidence | Return static type display and type locations independently. Keep selected declaration, implementation candidates and alternatives distinct. Preserve source, role and provenance on each fact. |
| Coverage | State scope and unsupported, ambiguous, stale, unavailable, incomplete or timed-out answers. Empty results cannot establish absence. |
| Acceptance | Synapse verifies file and build identity, source ranges and handle uniqueness. Only AST call evidence plus a validated static endpoint can enter a trusted path. Preserve independent evidence on disagreement. |

The minimal shape is a normalized result for the core. Keep batch
transport in [SCIP](https://github.com/scip-code/scip) where supported.
For point requests start with a local typed function or a small JSON
exchange over stdio suited to the adapter. Keep raw hover formatting out
of binding decisions. Add another transport only when the implementation
requires it. The two existing navigation tools continue to own projection.

## Decision for the next experiment

Prioritize Rust batch ingestion and C# direct semantic queries. Use one
offline replay with an immutable baseline index and a separate candidate
set. Compare the current, provider-only and combined answers. First close
the unscored Rust gap using paired feature and test builds, real Cargo
metadata, proc macros, inactive callers and renamed sources. Then measure
verified paths, unsupported claims, tokens, latency, peak memory and edit
recovery. Retire a language-specific rule only after its replacement
covers its proven cases and fallback behavior. Keep the baseline usable
without configured external tooling.
