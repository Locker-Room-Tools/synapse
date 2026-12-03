# Auditing default exclusions against tracked source files

The `venv` fix prompted a check for other directory names that hide maintained sources. We used the complete pinned Git tree manifests from the [large-repository baseline](large-repository-baseline.md) and Synapse commit `9cf64cd` (writer 9). For each tracked blob recognized by the language registry, we compared its path with discovery and attributed omissions to the first excluded path component and its deciding rule. Each corpus section states where persisted index contents were also checked.

## CPython

The complete [Git tree](https://github.com/python/cpython/tree/203e49aa3fbde9afa8521208552a27b971873621) has 5,784 blobs. Synapse recognizes 3,618 by language, including two Git symlinks. We compared the manifest with the current crawler and the SQLite `files.path` column. Each supported local path matched its Git blob, accounting for the two PowerShell files checked out with CRLF under the repository's attributes.

The archived writer-8 index contains 3,590 paths. A fresh writer-9 index contained 3,594 files and 172,166 symbols with zero failed files. Its file paths matched the crawler exactly and all were tracked. The four additions are `Lib/venv/__init__.py`, `Lib/venv/__main__.py` and the PowerShell and Fish activation scripts in `Lib/venv/scripts/common`. Of the 24 supported paths still excluded, 23 are under `Tools/build/` and one is under `Platforms/Apple/testbed/Python.xcframework/build/`. All 24 trace to the built-in directory rule `build/`. The audit used an isolated global configuration. The snapshot had no project ignore file. Applying the normal auto-detected .NET and Python preset rules to the complete manifest produced the same 24 exclusions.

These are checked-in build tools. The [frozen-module Make target](https://github.com/python/cpython/blob/203e49aa3fbde9afa8521208552a27b971873621/Makefile.pre.in#L1877-L1878) invokes `Tools/build/freeze_modules.py`, and the [Apple testbed preparation script](https://github.com/python/cpython/blob/203e49aa3fbde9afa8521208552a27b971873621/Platforms/Apple/testbed/prepare_python_code.sh#L3) sources the XCFramework shell helpers.

To include both directories in this checkout, append these lines to the project’s `.synapseignore`.

```gitignore
!/Tools/build/
!/Platforms/Apple/testbed/Python.xcframework/build/
```

To verify the override, we copied the 24 original files into their original relative paths alongside a generated control at `Output/build/ignored.py`. The default crawl returned zero files. With the two rules, SQLite contained exactly the 24 expected files and 692 symbols. Orientation returned `parse_frozen_specs` as an exact primary match at `Tools/build/freeze_modules.py:128` and `install_stdlib` at `Platforms/Apple/testbed/Python.xcframework/build/utils.sh:27`.

## Roslyn

The complete Git tree at [3b97f19](https://github.com/dotnet/roslyn/tree/3b97f1916f6b909b5534224aea0659ee52e9672b) contained 35,505 blobs. All local blob hashes matched Git. Synapse recognized 18,432 tracked source paths by filename. On an isolated copy with empty user configuration, the crawler returned all 18,432 before project ignore bootstrap. Normal first-run bootstrap selected the .NET preset and wrote its project rules. The same crawler then returned 18,321 paths, with no extras.

All 111 omissions came from two filename patterns. The project rule `*.g.cs` matched 66 paths and `*.Designer.cs` matched 45. Directory rules accounted for zero omissions. The excluded paths comprised 87 expected outputs in source-generator test suites, 15 generated Razor HTML completion files and nine resource or settings designer files. A scan of the first 2,500 characters found generation markers in 92 files. The other 19 were fixtures for [TestGenerationForVS18](https://github.com/dotnet/roslyn/blob/3b97f1916f6b909b5534224aea0659ee52e9672b/src/VisualStudio/IntegrationTest/Harness/SourceGeneratorUnitTests/TestServicesSourceGeneratorTests.cs#L178).

These exclusions can hide real definitions. For example, the production enum `HtmlElementKind` is declared in a file whose header names its generator and inputs. It matches the preset's intended generated-source exclusion. [HtmlElementKind.g.cs, line 15](https://github.com/dotnet/roslyn/blob/3b97f1916f6b909b5534224aea0659ee52e9672b/src/Razor/src/Razor/src/Microsoft.CodeAnalysis.Remote.Razor/Completion/Html/Generated/HtmlElementKind.g.cs#L15)

Full-tree counts measure discovery. For the existing SQLite index of `src/Compilers/CSharp/Portable/Syntax/`, the 139 persisted paths exactly matched the 139 recognized tracked paths in that slice.

## Implication for defaults

CPython provides two source-bearing directories named `build`. The two anchored project exceptions restored their declarations and retained pruning elsewhere. Roslyn provides evidence for the intended effect of the .NET generated-file patterns. Neither measurement estimates how often a generic `build/` directory holds disposable output across other projects. Keep the existing default and use the two path-specific exceptions when navigating this CPython revision.
