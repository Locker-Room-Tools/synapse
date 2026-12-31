"""Local backend inventory, helper installation and trusted client launch."""

import json
import os
import shutil
import subprocess
from argparse import Namespace
from hashlib import file_digest, sha256
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from shlex import quote
from tempfile import TemporaryDirectory

from synapse.cli.adapters import render_mcp_config
from synapse.cli.backend_detection import discover_backend_manifests
from synapse.cli.backend_release import stage_node_package, stage_release
from synapse.core.backend_paths import find_java_executable, find_java_helper, find_sourcekit_lsp
from synapse.core.languages import LANGUAGES, GrammarNotInstalledError, missing_grammars
from synapse.core.provenance import DISTRIBUTION_NAME
from synapse.core.semantics import (
    LuaPackage,
    PyrightCalls,
    TypeScriptCalls,
    has_kotlin_declarations,
    javac_version,
)
from synapse.core.semantics.jvm_build import model_path
from synapse.core.trust import is_trusted
from synapse.core.watch import (
    is_csharp_entry,
    jvm_sources,
    project_helper_paths,
    project_manifest_family,
    project_manifests,
    roslyn_provider,
    rust_tools,
    stage_go_sdk,
    valid_manifest_selection,
)
from synapse.core.workspace import data_root, require_workspace_path


def _java_helper() -> Path:
    return data_root() / "backends" / "java" / "SynapseJavac.class"


def _jdk_tools() -> tuple[Path, Path] | None:
    home = Path(os.environ.get("JAVA_HOME", ""))
    if not home.is_absolute():
        return None
    try:
        bin_dir = (home / "bin").resolve()
        suffix = ".exe" if os.name == "nt" else ""
        java, javac = (bin_dir / (name + suffix) for name in ("java", "javac"))
        if all(p.is_file() and os.access(p, os.X_OK) for p in (java, javac)):
            return java, javac
    except (OSError, RuntimeError):
        return None
    return None


def _activate_bundle(store: Path, stage: Path) -> Path:
    for slot in (store / "v1", store / "v2"):
        if not slot.exists(follow_symlinks=False):
            pointer = stage.parent / "active"
            pointer.write_bytes(slot.name.encode())
            stage.rename(slot)
            try:
                pointer.replace(store / "active")
            except OSError:
                slot.rename(stage)
                raise
            return slot
    raise ValueError(f"No free slot in {store}. Keep the active version.")


def _check_roslyn_files(stage: Path) -> None:
    for name in (
        "RoslynProject",
        "BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost",
    ):
        config = json.loads((stage / f"{name}.runtimeconfig.json").read_bytes())
        if not isinstance(config["runtimeOptions"], dict) or not config["runtimeOptions"]:
            raise ValueError(f"Invalid runtime options for {name}")
        manifest = json.loads((stage / f"{name}.deps.json").read_bytes())
        libraries = manifest["targets"][manifest["runtimeTarget"]["name"]]
        base = stage / name
        assets = {Path(key).name for lib in libraries.values() for key in lib.get("runtime", {})}
        if base.name + ".dll" not in assets:
            raise ValueError(f"Incomplete dependency manifest for {name}")
        for asset in sorted(assets):
            path = base.parent / asset
            if not path.is_file() or not path.stat().st_size:
                raise ValueError(f"Missing or empty {asset}")


def _check_pyright(stage: Path, node: str) -> None:
    PyrightCalls.check_package(stage)
    for name in (
        "index.js",
        "langserver.index.js",
        "dist/pyright.js",
        "dist/pyright-langserver.js",
        "dist/vendor.js",
        "dist/pyright-internal.js",
        "dist/typeshed-fallback/stdlib/builtins.pyi",
    ):
        path = stage / name
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing or empty {name}")
    result = subprocess.run(
        [node, "index.js", "--version"],
        cwd=stage,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        timeout=30,
        check=True,
    )
    if result.stdout.strip() != f"pyright {PyrightCalls.VERSION}".encode():
        raise ValueError("Incompatible Pyright CLI.")


def install_release(args: Namespace) -> int:
    with TemporaryDirectory() as tmp:
        stage = Path(tmp) / "verified"
        identity = stage_release(args.backend_provider, stage)
        if args.backend_provider == "go":
            return install_go(Namespace(helper=stage / "synapse-go", sha256=identity))
        return install_package(
            Namespace(family="csharp", package=stage / "roslyn"), provider=identity
        )


def install_package(args: Namespace, *, provider: str | None = None) -> int:
    source: Path | None = args.package
    family: str = args.family
    name, tool, requirement = {
        "csharp": ("Roslyn", "dotnet", "the .NET SDK"),
        "python": ("Pyright", "node", "Node.js"),
        "rust": ("Rust", "node", "Node.js, rustc and Cargo"),
    }[family]
    if source is not None and (not source.is_absolute() or not source.is_dir()):
        raise ValueError(f"Provide the absolute path to a trusted {name} directory.")
    runtime = shutil.which(tool)
    if not runtime or not Path(runtime).is_absolute():
        raise ValueError(f"Install {requirement} on PATH first.")
    data = data_root()
    store = data / "managed" / family
    try:
        current, active = project_helper_paths(data, family)
        if source is not None:
            source = source.resolve(strict=True)
            if store.is_relative_to(source):
                raise ValueError("The package must not contain the tool directory.")
        store.mkdir(parents=True, exist_ok=True, mode=0o700)
        with TemporaryDirectory(dir=store) as tmp:
            stage = Path(tmp) / "bundle"
            if source is None:
                stage_node_package(family, stage)
            else:
                shutil.copytree(source, stage, symlinks=True)
            if any(p.is_symlink() or p.is_junction() for p in stage.rglob("*")):
                raise ValueError(f"Use a {name} package without links.")
            entry = Path(current.name)
            if family == "rust":
                if (stage / entry).exists():
                    raise ValueError("Place rust-analyzer only in bin/ inside the package.")
                entry = "bin" / entry
                for package, version in (
                    ("@bufbuild/protobuf", "2.17.0"),
                    ("@scip-code/scip", "0.10.0"),
                ):
                    manifest = stage / "scip/node_modules" / package / "package.json"
                    info = json.loads(manifest.read_bytes())
                    if info.get("name") != package or info.get("version") != version:
                        raise ValueError(f"Expected {package} {version}")
                rust_tools(stage, stage / entry, stage / "scip", managed=True)
            elif family == "python":
                _check_pyright(stage, runtime)
            else:
                _check_roslyn_files(stage)
                observed = roslyn_provider(Path(runtime), stage / current.name)
                if observed is None or (provider is not None and observed != provider):
                    raise ValueError("Incompatible Roslyn helper protocol or provider.")
            if (
                active
                and os.access(current, os.X_OK if family == "rust" else os.R_OK)
                and _same_bundle(stage, active)
            ):
                print(current)
                return 0
            slot = _activate_bundle(store, stage)
    except (
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as exc:
        raise ValueError(
            f"{name} installation failed. Check {requirement} and the package. {exc}"
        ) from exc
    print(slot / entry)
    return 0


def _same_bundle(stage: Path, active: Path) -> bool:
    def files(root: Path) -> dict[Path, bytes]:
        hashes = {}
        for path in root.rglob("*"):
            if path.is_file():
                with path.open("rb") as stream:
                    hashes[path.relative_to(root)] = file_digest(stream, "sha256").digest()
        return hashes

    return not any(p.is_symlink() or p.is_junction() for p in active.rglob("*")) and files(
        stage
    ) == files(active)


def install_go(args: Namespace) -> int:
    source: Path = args.helper
    if not source.is_absolute() or not source.is_file():
        raise ValueError("Provide an absolute path to a trusted Go helper file.")
    if not shutil.which("go"):
        raise ValueError("Install the Go SDK on PATH first.")
    data = data_root()
    store = data / "managed/go"
    try:
        current, active = project_helper_paths(data, "go")
        store.mkdir(parents=True, exist_ok=True, mode=0o700)
        with TemporaryDirectory(dir=store) as tmp:
            stage = Path(tmp) / "bundle"
            stage.mkdir()
            helper = stage / current.name
            shutil.copyfile(source, helper)
            digest = sha256(helper.read_bytes()).hexdigest()
            if digest != args.sha256.lower():
                raise ValueError("Go helper SHA-256 mismatch.")
            helper.chmod(0o700)
            stage_go_sdk(helper)
            if (
                active
                and _file(current, executable=True)
                and _file(active / "goroot")
                and (active / "goroot").stat().st_nlink == 1
                and (active / "goroot").read_bytes() == (stage / "goroot").read_bytes()
                and sha256(current.read_bytes()).hexdigest() == digest
            ):
                print(current)
                return 0
            slot = _activate_bundle(store, stage)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError(f"Go helper installation failed: {exc}") from exc
    print(slot / current.name)
    return 0


def _publish_jvm(built: Path, dest: Path, digest: str) -> None:
    pin = built.with_suffix(".sha256")
    pin.write_text(digest, encoding="ascii")
    built.replace(dest)
    pin.replace(dest.with_suffix(".sha256"))


def install_java(_args: Namespace) -> int:
    tools = _jdk_tools()
    if not tools:
        raise ValueError(
            "Set JAVA_HOME to the absolute path of a trusted full JDK with java and javac."
        )
    java, javac = tools
    try:
        package = distribution(DISTRIBUTION_NAME)
        source = Path(str(package.locate_file("synapse/cli/SynapseJavac.java")))
        dest = _java_helper()
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp)
            (stage / source.name).write_bytes(source.read_bytes())
            env = {"HOME": tmp, "PATH": str(java.parent)}
            subprocess.run(
                [str(javac), "-proc:none", source.name],
                cwd=stage,
                env=env,
                stdout=subprocess.DEVNULL,
                check=True,
                timeout=30,
            )
            result = subprocess.run(
                [str(java), "-cp", ".", "SynapseJavac"],
                cwd=stage,
                env=env,
                stdout=subprocess.PIPE,
                check=True,
                timeout=30,
            )
            javac_version(result.stdout)
            built = stage / dest.name
            _publish_jvm(built, dest, sha256(built.read_bytes()).hexdigest())
    except (OSError, PackageNotFoundError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError(f"Java helper installation failed: {exc}") from exc
    print(dest)
    return 0


def kotlin_home() -> Path | None:
    home = Path(os.environ.get("KOTLIN_HOME", ""))
    if home.is_absolute():
        try:
            home = home.resolve(strict=True)
        except (OSError, RuntimeError):
            return None
        if all(
            _file(home / name)
            for name in ("build.txt", "lib/kotlin-compiler.jar", "lib/kotlin-stdlib.jar")
        ):
            return home
    return None


def _kotlin_plugin() -> Path:
    return data_root() / "backends/kotlin/synapse-kotlin.jar"


def _kotlin_build_tools(tools: tuple[Path, Path] | None, home: Path | None) -> tuple[Path, Path]:
    if os.name != "posix":
        raise ValueError("Kotlin helper installation requires POSIX.")
    if not tools or not _file(tools[0].parent / "jar", executable=True):
        raise ValueError("Set JAVA_HOME to a trusted full JDK with java, javac and jar.")
    if not home:
        raise ValueError(
            "Set KOTLIN_HOME to a trusted Kotlin distribution with build.txt and lib/."
        )
    return tools[0].parent, home


def install_kotlin(_args: Namespace) -> int:
    jdk, home = _kotlin_build_tools(_jdk_tools(), kotlin_home())
    try:
        package = distribution(DISTRIBUTION_NAME)
        script = Path(str(package.locate_file("synapse/cli/kotlin/build.sh")))
        dest = _kotlin_plugin()
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp) / "build"
            subprocess.run(
                ["/bin/sh", str(script), str(stage)],
                cwd=tmp,
                env={
                    "PATH": "/usr/bin:/bin",
                    "HOME": tmp,
                    "JDK_BIN": str(jdk),
                    "KOTLIN_HOME": str(home),
                },
                stdout=subprocess.DEVNULL,
                check=True,
                timeout=90,
            )
            jar = stage / dest.name
            if not has_kotlin_declarations(jar):
                raise ValueError("Unsupported Kotlin declaration protocol")
            digest = sha256(jar.read_bytes()).hexdigest()
            _publish_jvm(jar, dest, digest)
    except (OSError, PackageNotFoundError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError(f"Kotlin helper installation failed: {exc}") from exc
    print(dest)
    print(digest)
    return 0


def install_typescript(args: Namespace) -> int:
    if (args.workspace is None) != (args.mcp_config is None):
        raise ValueError("Provide --workspace and --mcp-config together.")
    root = config = None
    if args.workspace is not None:
        root, config = _workspace_config(args.workspace, "typescript", args.mcp_config)
    source: Path | None = args.package
    if source is not None and not source.is_absolute():
        raise ValueError("Provide the absolute path of a trusted TypeScript package.")
    node = shutil.which("node")
    if not node or not Path(node).is_absolute():
        raise ValueError("Install Node.js on PATH before installing TypeScript.")
    data = data_root()
    store = data / "managed/typescript"
    try:
        _, active = project_helper_paths(data, "typescript", workspace=root)
        if source is not None:
            source = source.resolve(strict=True)
            if store.is_relative_to(source):
                raise ValueError("The package must not contain the tool directory.")
        store.mkdir(parents=True, exist_ok=True, mode=0o700)
        with TemporaryDirectory(dir=store) as tmp:
            stage = Path(tmp) / "bundle"
            package = stage / "typescript"
            if source is None:
                stage.mkdir(mode=0o700)
                stage_node_package("typescript", package)
                source = package
            if not all(
                _file(source / f) for f in ("package.json", "lib/typescript.js", "lib/lib.d.ts")
            ):
                raise ValueError(
                    "Expected a complete TypeScript package with its standard library."
                )
            info = json.loads((source / "package.json").read_bytes())
            if (
                not isinstance(info, dict)
                or info.get("name") != "typescript"
                or info.get("version") != TypeScriptCalls.VERSION
            ):
                raise ValueError(f"Expected TypeScript {TypeScriptCalls.VERSION}.")
            helper = distribution(DISTRIBUTION_NAME).locate_file("synapse/cli/calls.cjs")
            if source != package:
                shutil.copytree(source, package, symlinks=True)
            if any(p.is_symlink() or p.is_junction() for p in package.rglob("*")):
                raise ValueError("Use a TypeScript package without links.")
            (package / "calls.cjs").write_bytes(Path(str(helper)).read_bytes())
            inputs = {
                "tsconfig.json": '{"compilerOptions":{"types":[],"jsx":"preserve"}}',
                "test.tsx": "function start() { return leaf() } function leaf() { return 1 }",
            }
            result = subprocess.run(
                [node, "calls.cjs", "./lib/typescript.js"],
                cwd=package,
                input=TypeScriptCalls.request(Path(tmp) / "project", inputs),
                stdout=subprocess.PIPE,
                timeout=30,
                check=True,
            )
            reply = json.loads(result.stdout)
            if (
                not isinstance(reply, dict)
                or reply.get("version") != TypeScriptCalls.VERSION
                or not reply.get("calls")
            ):
                raise ValueError("TypeScript failed the test call.")
            slot = (
                active if active and _same_bundle(stage, active) else _activate_bundle(store, stage)
            )
    except (
        OSError,
        RuntimeError,
        PackageNotFoundError,
        subprocess.SubprocessError,
        ValueError,
    ) as exc:
        raise ValueError(f"TypeScript helper installation failed: {exc}") from exc
    if config is None:
        print(slot / "typescript/calls.cjs")
    else:
        print(config, end="")
    return 0


def _tool(name: str) -> bool:
    path = shutil.which(name)
    return bool(path and Path(path).is_absolute())


def _status(name: str, found: bool) -> str:
    return f"{name}={'found' if found else 'missing'}"


def _file(path: Path, *, executable: bool = False) -> bool:
    try:
        return (
            path.is_file()
            and path.resolve(strict=True) == path
            and (not executable or os.access(path, os.X_OK))
        )
    except (OSError, RuntimeError):
        return False


def _project_files(data: Path, family: str, *, workspace: Path | None = None) -> tuple[str, str]:
    try:
        helper, bundle = project_helper_paths(data, family, workspace=workspace)
    except (OSError, RuntimeError, ValueError):
        fix = f"check managed/{family}/active and its v1 or v2 directory"
        return f"invalid tool selection: {fix}", fix.capitalize() + "."
    checks = {str(helper.relative_to(data)): _file(helper, executable=family in {"go", "rust"})}
    if family == "typescript":
        package = helper.parent if bundle else helper.parent / "node_modules/typescript"
        checks["typescript.js"] = _file(package / "lib/typescript.js")
    elif family == "rust":
        modules = (bundle or data) / "scip/node_modules"
        for package_name in ("@bufbuild/protobuf", "@scip-code/scip"):
            checks[package_name] = _file(modules / package_name / "package.json")
    elif family == "csharp" and bundle:
        host = bundle / "BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll"
        checks["MSBuild host"] = _file(host)
    elif family == "python":
        checks["Pyright server"] = _file(helper.parent / "dist/pyright-langserver.js")
    missing = [name for name, found in checks.items() if not found]
    fix = ""
    if missing and family == "go":
        fix = f"Run synapse backend install go --helper FILE --sha256 DIGEST for {helper.name}."
    elif missing and family == "python":
        fix = f"Run synapse backend install python. Missing: {', '.join(missing)}."
    elif missing and family == "rust":
        fix = f"Run synapse backend install rust --package DIR. Missing: {', '.join(missing)}."
    elif missing and family == "csharp":
        fix = f"Run synapse backend install csharp --package DIR. Missing: {missing[0]}."
    elif missing:
        fix = (
            "Run synapse backend install typescript."
            if family == "typescript"
            else f"Stage the {family} helper in the data directory. Missing: {', '.join(missing)}."
        )
    return ", ".join(_status(name, found) for name, found in checks.items()), fix


def _java_tools() -> None:
    jdk = _jdk_tools() is not None
    helper = _java_helper()
    installed = find_java_helper() is not None
    print("Java (javac) | verified call paths and fixed call definitions | automatic or explicit")
    print("  Automatic: standalone sources or a minimal dependency-free Gradle or Maven JAR.")
    print("  Trusted builds: synapse backend install java --project . (runs build code).")
    print("  " + _status("JAVA_HOME java + javac", jdk) + ", " + _status(str(helper), installed))
    print("  " + _status("JAVA_HOME java", find_java_executable() is not None))
    if not jdk:
        print("  Set JAVA_HOME to a trusted full JDK with java and javac.")
    if not installed:
        print("  Build with synapse backend install java.")
    elif not _file(helper.with_suffix(".sha256")):
        print("  For automatic setup, rerun synapse backend install java.")
    print(
        "  serve: --java-source-dir DIR or repeated --java-source FILE"
        " (overrides: --java-executable PATH --java-helper PATH)"
    )


def _external_tool(name: str, package: str) -> None:
    path = find_sourcekit_lsp() if name == "sourcekit-lsp" else shutil.which(name)
    if path and Path(path).is_absolute():
        print(f"  {name} on PATH=found ({str(path)!r})")
    else:
        print(f"  {name} on PATH=missing. Install {package} on the host.")


def _swift_tools() -> None:
    print("Swift (SourceKit-LSP) | saved definitions only | isolated SwiftPM package on POSIX")
    _external_tool("sourcekit-lsp", "a Swift toolchain")
    print("  Use --swift-sourcekit-lsp [PATH].")


def _kotlin_tools() -> None:
    tools, home = _jdk_tools(), kotlin_home()
    plugin = _kotlin_plugin()
    installed = _file(plugin)
    print("Kotlin (kotlinc) | Kotlin definitions or static Java paths | POSIX")
    print("  Trusted builds: synapse backend install kotlin --project . (runs build code).")
    print(
        "  "
        + ", ".join(
            (
                _status("JAVA_HOME java + javac", tools is not None),
                _status("KOTLIN_HOME", home is not None),
                _status(str(plugin), installed),
            )
        )
    )
    try:
        _kotlin_build_tools(tools, home)
    except ValueError as exc:
        print(f"  {exc}")
    if installed:
        if not _file(plugin.with_suffix(".sha256")):
            print("  For automatic setup, rerun synapse backend install kotlin.")
    else:
        print("  Build with synapse backend install kotlin.")
    print('  mode="definition": repeat --kotlin-source FILE with --kotlin-plugin PATH SHA256')
    print(
        "  serve: --kotlin-caller FILE --kotlin-target FILE SHA256 "
        "--kotlin-jar PATH SHA256 --kotlin-plugin PATH SHA256"
    )


PROJECT_BACKENDS = (
    ("csharp", "C# (Roslyn)", "restored *.csproj", ("dotnet",)),
    ("go", "Go", "go.mod", ("go",)),
    ("python", "Python (Pyright)", "pyrightconfig.json", ("node",)),
    ("rust", "Rust (rust-analyzer)", "Cargo.toml + Cargo.lock", ("cargo", "rustc", "node")),
    (
        "typescript",
        "TypeScript / TSX / checked JavaScript",
        "tsconfig.json or jsconfig.json",
        ("node",),
    ),
)


def _jvm_candidate(root: Path) -> tuple[str, tuple[str, ...]]:
    layout, release, files = jvm_sources(root)
    if release is not None:
        layout += f" (JDK {release})"
    return layout, files


def preview_backend_install(args: Namespace) -> int:
    """Report manifest candidates and prerequisites before any installation."""
    directory = args.detect_workspace if args.detect_workspace is not None else Path(".")
    try:
        root = require_workspace_path(directory)
        candidates, partial = discover_backend_manifests(root)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Cannot read workspace directory: {directory}") from exc

    print(f"Workspace: {str(root)!r}")
    print("Preview only. Tool readiness and trust require separate verification.")
    if partial:
        print("Partial discovery: a scan limit was reached or a path could not be read.")
    if not candidates and not partial and os.name == "posix":
        try:
            layout, files = _jvm_candidate(root)
        except (OSError, RuntimeError, ValueError):
            if any(
                (root / name).is_file()
                for name in (
                    "pom.xml",
                    "settings.gradle",
                    "settings.gradle.kts",
                    "build.gradle",
                    "build.gradle.kts",
                )
            ):
                print("Gradle or Maven detected. Review the build before running it.")
                print("For trusted Java or Kotlin builds, use --project with backend install.")
                print("Check synapse backend list java or synapse backend list kotlin.")
                return 0
        else:
            family = "java" if files[0].endswith(".java") else "kotlin"
            unit = "file" if len(files) == 1 else "files"
            print(f"{layout} candidate: {family} ({len(files)} {unit}).")
            print(f"  synapse backend install {family}")
            print("  Only if trusted: synapse trust . (from the workspace root)")
            return 0
    if not candidates:
        print("JVM setup: use synapse backend list java or synapse backend list kotlin.")
        print("No supported backend manifests found. Check the directory and ignore rules.")
        return 0

    for family, label, _, tools in PROJECT_BACKENDS:
        if family not in candidates:
            continue
        names = candidates[family]
        choices = [
            name
            for name in names
            if name.isprintable() and not name.startswith("-") and valid_manifest_selection((name,))
        ]
        print(f"\n{label} | Requires on PATH: {', '.join(tools)}")
        flags = "--helper FILE --sha256 DIGEST" if family == "go" else "--package DIR"
        if family in {"go", "csharp"}:
            print(
                f"  macOS arm64, Linux x86_64 or Windows x64 release: "
                f"synapse backend install {family}"
            )
        elif family in {"typescript", "python"}:
            print(f"  Pinned npm archive: synapse backend install {family}")
        print(f"  Manual helper setup: synapse backend install {family} {flags}")
        if family == "csharp":
            print("  Requires restored obj/project.assets.json beside the selected project.")
        elif family == "rust":
            if _file(root / "Cargo.lock"):
                print("  Cargo.lock found. Freshness untested.")
            else:
                print("  Cargo.lock missing or linked. Restore it beside Cargo.toml.")
            print("  Check tools and helper files: synapse backend list rust --workspace DIR")
        if len(choices) > 1:
            print("  Choose a project explicitly.")
        for name in names:
            if name in choices:
                print(f"  {name!r}: --approve-manifest {quote(name)}")
            elif family == "go" and name.isprintable():
                module_root = root / Path(name).parent
                print(f"  {name!r}: repeat detection with --workspace {str(module_root)!r}")
            else:
                print(f"  {name!r}: use a manifest path supported by --approve-manifest.")
        if "go.work" in choices:
            print("  Choose go.work for a shared Go build after reviewing its module paths.")
        if family == "go" and any(name.endswith("/go.mod") for name in choices):
            print("  A Go-only session can select one or two sibling modules.")
            if len(candidates) > 1:
                print("  Use a separate session for independently selected sibling Go modules.")

    print("\nFor a trusted workspace, use these selections with synapse serve --workspace DIR.")
    if len(candidates) > 1:
        print("For compatible selections, repeat --approve-manifest once per family.")
    return 0


def _workspace_selection(
    directory: Path, provider: str | None, *, include_go_work: bool
) -> tuple[Path, list[Path], list[Path]]:
    try:
        root = directory.resolve(strict=True)
        manifests = sorted(project_manifests(root, include_go_work=include_go_work))
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Cannot read workspace directory: {directory}") from exc

    selected = [
        path
        for path in manifests
        if provider is None or project_manifest_family(path.name) == provider
    ]
    return root, manifests, selected


def _manifest_entries(selected: list[Path]) -> tuple[tuple[str, ...], bool]:
    entries = tuple(path.name for path in selected)
    usable = valid_manifest_selection(entries) and all(
        _file(path) and not path.name.startswith("-") and path.name.isprintable()
        for path in selected
    )
    return entries, usable


def _usable_project(root: Path, name: str) -> bool:
    return (
        is_csharp_entry(name)
        and name.isprintable()
        and not name.startswith("-")
        and _file(root / name)
    )


def _selected_project(root: Path, project: str) -> tuple[str, ...]:
    if not _usable_project(root, project):
        raise ValueError("Expected a regular, unlinked workspace-relative .csproj path.")
    return (project,)


def _csharp_choices(root: Path) -> tuple[list[str], bool]:
    """Offer explicit selection for nested, ambiguous or incomplete discovery."""
    projects: list[str] = []
    remaining = 20_000
    partial = False

    def unreadable(error: OSError) -> None:
        nonlocal partial
        partial = True

    for directory, dirs, files in root.walk(on_error=unreadable):
        remaining -= len(dirs) + len(files)
        if remaining < 0:
            return projects, True
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in {".git", "bin", "obj", "node_modules"} and not (directory / d).is_junction()
        )
        for file in sorted(files):
            if file.endswith(".csproj"):
                name = (directory / file).relative_to(root).as_posix()
                if _usable_project(root, name):
                    if len(projects) == 20:
                        return projects, True
                    projects.append(name)
    if not partial and len(projects) == 1 and "/" not in projects[0]:
        return [], False
    return projects, partial


def _workspace_config(
    directory: Path, provider: str | None, agent: str, project: str | None = None
) -> tuple[Path, str]:
    root, _, selected = _workspace_selection(directory, provider, include_go_work=True)
    if project is not None:
        entries = _selected_project(root, project)
        return root, render_mcp_config(root, agent_id=agent, manifests=entries)
    if provider == "csharp":
        projects, partial = _csharp_choices(root)
        if projects or partial:
            raise ValueError("Select one C# entry with --project PATH relative to the workspace.")
    entries, usable = _manifest_entries(selected)
    if not entries:
        raise ValueError("No matching root manifest. Check the workspace and language.")
    if not usable:
        raise ValueError(
            "Expected one regular, unlinked root manifest per selected backend family."
        )
    return root, render_mcp_config(root, agent_id=agent, manifests=entries)


CLIENT_COMMANDS = {"codex": "codex", "claude-code": "claude", "opencode": "opencode"}


def start_backend(args: Namespace) -> int:
    """Preview or launch an installed client with a process-scoped workspace grant."""
    root, manifests, _ = _workspace_selection(args.workspace, None, include_go_work=True)
    if args.project is not None:
        entries, usable = _selected_project(root, args.project), True
    else:
        entries, usable = _manifest_entries(manifests)
    if (
        not usable
        or len(entries) != 1
        or entries[0] == "go.work"
        or (family := project_manifest_family(entries[0])) not in {"go", "csharp", "typescript"}
    ):
        raise ValueError(
            "Use one unlinked root manifest (go.mod, *.csproj, tsconfig.json or jsconfig.json). "
            "For C# select --project PATH. Otherwise use "
            "synapse backend list --workspace DIR --mcp-config AGENT."
        )
    if family == "csharp" and args.project is None:
        choices, partial = _csharp_choices(root)
        if choices or partial:
            raise ValueError("Select one C# entry with --project PATH relative to the workspace.")
    if family == "csharp" and not _file((root / entries[0]).parent / "obj/project.assets.json"):
        raise ValueError(
            "Missing or linked obj/project.assets.json. Run dotnet restore in the trusted project."
        )
    data = data_root().resolve()
    if data.is_relative_to(root):
        raise ValueError("Keep the Synapse data directory outside the workspace.")
    files, fix = _project_files(data, family, workspace=root)
    if fix:
        raise ValueError(f"{fix} Data directory: {data}")

    def executable(name: str) -> str:
        tool = shutil.which(name)
        if (
            not tool
            or not Path(tool).is_absolute()
            or Path(tool).is_relative_to(root)
            or Path(tool).resolve().is_relative_to(root)
        ):
            raise ValueError(f"Put a trusted {name} executable outside the workspace on PATH.")
        return tool

    client = executable(CLIENT_COMMANDS[args.agent])
    _, label, _, tools = next(row for row in PROJECT_BACKENDS if row[0] == family)
    runtimes = [executable(tool) for tool in tools]
    print(f"Client: {client}")
    print(f"Project: {entries[0]} ({label})")
    print(f"Runtime: {', '.join(runtimes)}")
    print(f"Helpers under {data}: {files}")
    print(f"Working directory and SYNAPSE_TRUSTED_WORKSPACE: {root}")
    print("The client and its children may run project tools. No MCP settings will be edited.")
    if args.project is not None:
        print("Use a 0.35.0+ server and updated integration. Older versions may ignore --project.")
    print("Requires an installed Synapse integration. Backend not verified.")
    if not args.trust:
        print("Preview only. Repeat with --trust to launch the client for this workspace.")
        return 0
    print("To revoke, exit the client and restart without the grant.", flush=True)
    env = dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root))
    if args.project is None:
        env.pop("SYNAPSE_CSHARP_PROJECT", None)
    else:
        env["SYNAPSE_CSHARP_PROJECT"] = args.project
    try:
        return subprocess.run(
            [client],
            cwd=root,
            env=env,
            check=False,
        ).returncode
    except OSError as exc:
        raise ValueError(f"Cannot start {client}: {exc}") from exc


def _workspace_status(
    directory: Path, provider: str | None
) -> tuple[dict[str, str], dict[str, str]]:
    root, manifests, selected = _workspace_selection(directory, provider, include_go_work=False)
    entries, usable = _manifest_entries(selected)
    go_work = root / "go.work"
    if provider == "go" and not selected and go_work.is_file():
        manifests = selected = [go_work]

    grant = os.getenv("SYNAPSE_TRUSTED_WORKSPACE")
    trusted = is_trusted(root)
    if grant is None:
        trust = "saved" if trusted else "unset or unavailable"
    else:
        trust = "exact match" if trusted else "mismatch"
        trust += " (SYNAPSE_TRUSTED_WORKSPACE)"
    print(f"Workspace: {root}")
    print(f"Trust: {trust}. Backend not verified.")
    projects, partial = _csharp_choices(root) if provider == "csharp" else ([], False)
    if projects or partial:
        print("C# entries (excluding .git, bin, obj and node_modules):")
        for project in projects:
            print(f"  {project}")
        if partial:
            print("  Partial list: discovery limit reached or directory unreadable.")
        return {"csharp": "Preview one entry with --project PATH --mcp-config AGENT."}, {}
    if provider in ("java", "kotlin"):
        try:
            if manifests or os.name != "posix":
                raise ValueError("Automatic JVM setup requires a single POSIX workspace")
            if model_path(root).is_file():
                print("Saved JVM build. Repeat install --project after build changes.")
                return {}, {}
            layout, files = _jvm_candidate(root)
            if not files[0].endswith(".java" if provider == "java" else ".kt"):
                raise ValueError("Different JVM language")
            print(f"{layout} candidate. Files: {len(files)}. Classpath unverified.")
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Automatic JVM lookup unavailable: {exc}. Use explicit inputs if applicable.")
    elif provider in ("swift", "php", "c", "cpp", "dart", "lua"):
        print("Manifest: explicit activation required. Use the serve options below.")
    elif not manifests:
        print("Manifest: No supported root manifest. Check the workspace directory.")
    elif len(manifests) > 1:
        names = ", ".join(ascii(path.name) for path in manifests[:5])
        if len(manifests) > 5:
            names += f", +{len(manifests) - 5} more"
        print(f"Multiple root manifests: {names}. Automatic selection is disabled.")
        if not entries:
            print(f"  No root manifest selects {provider}.")
        elif usable and all(not name.endswith(".csproj") for name in entries):
            print(
                "  To approve these projects with --workspace DIR: "
                + " ".join(f"--approve-manifest {name}" for name in entries)
            )
        else:
            print("  Use --workspace DIR and --approve-manifest once per selected backend family.")
        if "Cargo.toml" in entries and not _file(root / "Cargo.lock"):
            print("  Cargo.lock missing or linked. Check the lockfile before serving.")
    else:
        manifest = manifests[0]
        print(f"Manifest: {manifest.name!r}")
        if manifest.is_symlink():
            print("  Symlink rejected. Use a regular root manifest.")
        elif provider and project_manifest_family(manifest.name) != provider:
            print(f"  This manifest does not select {provider}. Check the project root.")
        elif manifest.name == "go.work":
            print("  Use --approve-manifest go.work with an updated Go helper.")
        elif manifest.name == "Cargo.toml" and not _file(root / "Cargo.lock"):
            print("  Cargo.lock missing or linked. Check the lockfile before serving.")

    steps: dict[str, str] = {}
    launches: dict[str, str] = {}
    for family, _, expected, _ in PROJECT_BACKENDS:
        if provider and family != provider:
            continue
        candidates = [p for p in selected if project_manifest_family(p.name) == family]
        if not candidates and family == "go" and go_work.is_file():
            candidates = [go_work]
        if not candidates:
            steps[family] = f"Select a workspace root containing {expected}."
        elif len(candidates) > 1:
            steps[family] = "Choose one root manifest for this family with --approve-manifest."
        elif not _file(candidates[0]):
            steps[family] = "Use a regular, unlinked root manifest."
        elif family == "rust" and not _file(root / "Cargo.lock"):
            steps[family] = "Restore a current, unlinked Cargo.lock beside Cargo.toml."
        elif family == "csharp" and not _file(root / "obj/project.assets.json"):
            steps[family] = (
                "Missing or linked obj/project.assets.json. Run dotnet restore only if trusted."
            )
        elif not trusted:
            launches[family] = (
                "Review SYNAPSE_TRUSTED_WORKSPACE. It overrides saved trust."
                if grant is not None
                else "Run synapse trust DIR only if you trust this workspace."
            )
        elif len(manifests) > 1 or candidates[0].name == "go.work":
            entry = "PROJECT.csproj" if family == "csharp" else candidates[0].name
            launches[family] = f"Run synapse serve --workspace DIR --approve-manifest {entry}."
    return steps, launches


def list_backends(args: Namespace) -> int:
    """Report passive host observations separately from project activation."""
    name = args.language
    provider = "typescript" if name in TypeScriptCalls.LANGUAGES else name
    if args.project is not None and not (name == "csharp" and args.workspace and args.mcp_config):
        raise ValueError(
            "Use backend list csharp --workspace DIR --project PATH --mcp-config AGENT."
        )
    if args.lua_ls or args.lua_source or (name == "lua" and args.mcp_config):
        if not (
            name == "lua" and args.workspace and args.mcp_config and args.lua_ls and args.lua_source
        ):
            raise ValueError(
                "Use backend list lua --workspace DIR --mcp-config AGENT "
                "--lua-ls PATH and repeated --lua-source FILE."
            )
        try:
            root = require_workspace_path(args.workspace)
        except (OSError, RuntimeError) as exc:
            raise ValueError(f"Cannot read workspace directory: {args.workspace}") from exc
        try:
            package = LuaPackage.capture(root, args.lua_ls, tuple(args.lua_source))
        except GrammarNotInstalledError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(
                "Check SYNAPSE_TRUSTED_WORKSPACE, --lua-ls and --lua-source on POSIX."
            ) from exc
        flags = (
            "--lua-ls",
            str(package.binary),
            *(f"--lua-source={path}" for path in package.files),
        )
        print(render_mcp_config(root, agent_id=args.mcp_config, serve_args=flags), end="")
        return 0
    if args.mcp_config:
        if args.workspace is None:
            raise ValueError("--mcp-config requires --workspace DIR.")
        _, config = _workspace_config(args.workspace, provider, args.mcp_config, args.project)
        print(config, end="")
        return 0
    languages = LANGUAGES if name is None else {name: LANGUAGES[name]}
    missing = set(missing_grammars()).intersection(
        spec.tree_sitter_name for spec in languages.values()
    )
    scope = name or f"{len(languages)} entries"
    print(f"Structural navigation ({scope}): indexed symbols and source")
    for absent, label in ((False, "Grammar detected"), (True, "Grammar missing")):
        names = [
            name for name, spec in languages.items() if (spec.tree_sitter_name in missing) == absent
        ]
        print(f"  {label}: {', '.join(names) or 'none'}")
    if missing:
        print("  To download missing grammars explicitly: synapse grammars install")
    print(
        "  Structural calls and paths: "
        + (", ".join(name for name, spec in languages.items() if spec.call_usage_kinds) or "none")
    )

    projects = [row for row in PROJECT_BACKENDS if provider is None or row[0] == provider]
    if args.workspace is not None and not args.workspace.is_dir():
        raise ValueError(f"Cannot read workspace directory: {args.workspace}")
    if not projects and provider not in (
        "swift",
        "java",
        "kotlin",
        "php",
        "c",
        "cpp",
        "dart",
        "lua",
    ):
        print("Structural navigation only.")
        return 0
    data = data_root()
    print("\nSemantic backends: file checks only. Versions, eligibility and readiness untested.")
    if args.workspace is not None:
        steps, launches = _workspace_status(args.workspace, provider)
    else:
        grant = "set, unchecked" if os.environ.get("SYNAPSE_TRUSTED_WORKSPACE") else "unset"
        print(
            f"Activation: SYNAPSE_TRUSTED_WORKSPACE is {grant}. Only grant the exact trusted root."
        )
    print("Use synapse serve --workspace DIR. No server is started or queried here.")
    if provider in (None, "java", "kotlin"):
        print(
            "On POSIX, install the helper and run synapse trust DIR for self-contained projects. "
            "For other layouts use explicit source flags on synapse serve."
        )
    if projects or provider in ("java", "kotlin"):
        print('synapse_inspect mode="path": require status found and scope verified-backend-calls.')
    if projects:
        print(f"\nVerified call paths | trusted workspace | data: {data}")
        for family, label, manifest, tools in projects:
            print(f"{label} | {manifest}")
            paths = {tool: _tool(tool) for tool in tools}
            print("  " + ", ".join(_status(t + " on PATH", found) for t, found in paths.items()))
            files, fix = _project_files(data, family)
            print("  " + files)
            if args.workspace is None and fix:
                print("  Next: " + fix)
            if args.workspace is not None:
                missing_tools = [t for t, found in paths.items() if not found]
                if missing_tools:
                    fix = f"Install or expose on PATH: {', '.join(missing_tools)}."
                step = (
                    steps.get(family)
                    or fix
                    or launches.get(family)
                    or (
                        'Only files checked. Start serve and use synapse_inspect mode="path" '
                        'with caller and target handles. Require status="found" and '
                        'coverage.scope="verified-backend-calls".'
                    )
                )
                print(f"  Next: {step}")
        if provider in (None, "go"):
            print("  For a shared build, use --workspace DIR --approve-manifest go.work.")
            print("  Independent builds: --approve-manifest a/go.mod --approve-manifest b/go.mod.")
        if provider == "csharp" and args.workspace is None:
            print("  For nested C#, use serve --workspace DIR --approve-manifest Api/Api.csproj.")
        if provider is None:
            print("  For nested C# projects, use synapse backend list csharp --workspace DIR.")
            print(
                "Repeat --approve-manifest with --workspace DIR for each selected backend family."
            )
        if provider in (None, "typescript"):
            print("  For .js files, enable checkJs. In tsconfig.json also enable allowJs.")
        if provider not in ("typescript", "go", "csharp", "python", "rust"):
            print("Install missing PATH tools and stage helpers under the data directory.")
    if provider is None:
        print("\nExplicit activation")
    if projects or provider in ("java", "swift", "php", "c", "cpp", "dart", "lua"):
        print('synapse_inspect mode="definition": one caller handle, line and UTF-8 byte column.')
    if provider in (None, "java"):
        _java_tools()
    if provider in (None, "swift"):
        _swift_tools()
    if provider in (None, "dart"):
        print("Dart (Dart SDK) | prefixed calls in approved root-level files on POSIX")
        _external_tool("dart", "the Dart SDK")
        print("  Use --dart PATH and repeat --dart-source FILE for caller and target.")
    if provider in (None, "lua"):
        print("Lua (LuaLS) | dot calls in approved workspace-relative files on POSIX")
        _external_tool("lua-language-server", "Lua Language Server")
        print("  Use --lua-ls PATH and repeat --lua-source FILE for caller and target.")
        print("  To preview a client entry, pass the same Lua flags to")
        print("  synapse backend list lua --workspace DIR --mcp-config AGENT")
    if provider in (None, "c", "cpp"):
        print("C/C++ (clangd) | direct calls into sibling headers on POSIX")
        _external_tool("clangd", "LLVM with clangd")
        print("  Use --clangd PATH and repeat --clang-source FILE for source and headers.")
    if provider in (None, "php"):
        print("PHP (PHPantom) | static method definitions | one Composer PSR-4 mapping on POSIX")
        _external_tool("phpantom_lsp", "PHPantom")
        print("  Use --phpantom PATH with --php-source-dir DIR or repeat --php-source FILE.")
    if provider in (None, "kotlin"):
        _kotlin_tools()
    if provider is None:
        print("Other registered languages have structural navigation only.")
    print("See https://synapse.lockertools.org/docs/installation/#optional-tool-directories")
    return 0
