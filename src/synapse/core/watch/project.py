"""Select local analysis for one host-trusted workspace at server startup."""

import hashlib
import json
import os
import stat
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from threading import Event

from synapse.core.semantics import (
    GoProducer,
    PyrightCalls,
    RoslynCalls,
    RustProducer,
    Snapshot,
    TypeScriptCalls,
)
from synapse.core.trust import is_trusted, saved_jvm
from synapse.core.watch.java import javac_workspace
from synapse.core.watch.kotlin import kotlin_workspace
from synapse.core.watch.semantic import Batch, PathOwners, SemanticWorkspace
from synapse.core.watch.typescript import (
    TS_CONFIGS,
    TS_INPUTS,
    TS_LANGUAGES,
    EntryLimit,
    NestedConfig,
    Project,
    TypeScriptWorkspace,
    conflicting_config,
    unsupported_source,
)
from synapse.core.workspace import data_root

_MANIFEST_FAMILIES = {
    "go.mod": "go",
    "go.work": "go",
    "Cargo.toml": "rust",
    **dict.fromkeys(TS_CONFIGS, "typescript"),
    "pyrightconfig.json": "python",
}


def _raise(error: OSError) -> None:
    raise error


def project_manifest_family(manifest: str) -> str:
    """Return the backend family of a known project manifest."""
    if _go_entry(manifest):
        return "go"
    return "csharp" if manifest.endswith(".csproj") else _MANIFEST_FAMILIES[manifest]


def project_manifests(
    root: Path, *, only: str | None = None, include_go_work: bool = False
) -> list[Path]:
    """List root candidates, including symlinks, without probing providers."""
    candidates = [
        path
        for path in root.iterdir()
        if (only is None or path.name == only)
        and (path.name in _MANIFEST_FAMILIES or path.suffix == ".csproj")
        and path.is_file()
    ]
    # An opt-in go.work must not disable existing automatic manifest selection.
    if not include_go_work and only is None and len(candidates) > 1:
        return [path for path in candidates if path.name != "go.work"]
    return candidates


def is_csharp_entry(name: str) -> bool:
    """Require a portable workspace-relative path before probing a host selection."""
    path = Path(name)
    return (
        path.suffix == ".csproj"
        and not path.anchor
        and not {"..", ".git"}.intersection(path.parts)
        and not any(char in name for char in ("\\", ":", "\x00"))
        and path.as_posix() == name
    )


def _go_entry(name: str) -> bool:
    directory, _, manifest = name.partition("/")
    return (
        manifest == "go.mod"
        and directory.casefold() not in {"", ".", "..", ".git"}
        and directory.isprintable()
        and "\\" not in directory
        and ":" not in directory
    )


def valid_manifest_selection(manifests: tuple[str, ...]) -> bool:
    """Allow one entry per family or up to two independent child Go modules."""
    if not all(isinstance(name, str) for name in manifests):
        return False
    if manifests and _go_entry(manifests[0]):
        return (
            len(manifests) <= 2
            and all(_go_entry(name) for name in manifests)
            and len({name.casefold() for name in manifests}) == len(manifests)
        )
    families: set[str] = set()
    for name in manifests:
        if name not in _MANIFEST_FAMILIES and not is_csharp_entry(name):
            return False
        families.add(project_manifest_family(name))
    return len(families) == len(manifests)


def _manifest(root: Path, *, only: str | None = None) -> str | None:
    if only and (is_csharp_entry(only) or _go_entry(only)):
        path = root / only
        return only if path.resolve(strict=False) == path and path.is_file() else None
    entries = project_manifests(root, only=only)
    return entries[0].name if len(entries) == 1 and not entries[0].is_symlink() else None


def _inputs(
    root: Path,
    manifest: str,
    *,
    paired: bool = False,
    references: bool = False,
    observe_names: Callable[[bytes], None] | None = None,
) -> dict[str, bytes]:
    if _manifest(root, only=manifest if paired else None) != manifest:
        raise ValueError("Missing or ambiguous project manifest")
    child_go = _go_entry(manifest)
    scan_root = (root / manifest).parent if child_go else root
    rust = manifest == "Cargo.toml"
    typescript = manifest in TS_CONFIGS
    python = manifest == "pyrightconfig.json"
    suffixes: tuple[str, ...]
    files: tuple[str, ...]
    if python:
        suffixes = (".py", ".pyi")
        files = (manifest,)
    elif typescript:
        suffixes = TS_INPUTS
        files = ()
    elif manifest.endswith(".csproj"):
        suffixes = (".cs", ".csproj", ".props", ".targets", ".proj", ".editorconfig")
        files = ("project.assets.json", "global.json", "packages.lock.json")
    elif rust:
        suffixes = (".rs", ".toml")
        files = ("Cargo.lock", "rust-toolchain")
    else:
        suffixes = (".go",)
        files = ("go.mod", "go.sum")
        if manifest == "go.work":
            files += ("go.work", "go.work.sum")
    sources: dict[str, bytes] = {}
    remaining = 8 * 1024 * 1024
    for folder, dirs, names in scan_root.walk(on_error=_raise):
        if ".git" in dirs:
            dirs.remove(".git")
        if child_go and (
            ("go.mod" in names and folder != scan_root)
            or "go.work" in names
            or any((folder / d).is_junction() for d in dirs)
        ):
            raise ValueError("Expected an independent Go module")
        if observe_names is not None:
            # MSBuild Exists() can use files outside the content capture list.
            dirs.sort()
            names.sort()
            # Replacing a regular flag with a link can leave the filename unchanged.
            with os.scandir(folder) as entries:
                links = sorted(entry.name for entry in entries if entry.is_symlink())
            observe_names(json.dumps((folder.relative_to(root).as_posix(), names, links)).encode())
        if rust and folder == root and "target" in dirs:
            dirs.remove("target")
        dependency = typescript and "node_modules" in folder.relative_to(root).parts
        if python:
            if ".venv" in dirs or "pyvenv.cfg" in names:
                raise ValueError("Project Python environment is unsupported")
            if "__pycache__" in dirs:
                dirs.remove("__pycache__")
        for name in names:
            path = folder / name
            if (python or typescript) and (
                path.is_symlink() or (python and name == manifest and folder != root)
            ):
                raise ValueError("Unsupported linked input or nested project")
            if python and name.endswith((".pth", ".so", ".pyd")):
                raise ValueError("Unsupported Python input")
            if (
                typescript
                and conflicting_config(name, manifest, nested=folder != root, dependency=dependency)
                and not (references and name == manifest == "tsconfig.json" and not dependency)
            ):
                raise ValueError("Unsupported nested or ambiguous TypeScript configuration")
            if typescript and not dependency and unsupported_source(name):
                raise ValueError("Unsupported TypeScript input")
            if (
                not dependency
                and name not in files
                and not name.endswith(suffixes)
                and not (rust and path == root / ".cargo/config")
            ):
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError("Unsupported project input")
            if typescript or python or child_go or manifest == "go.work":
                with path.open("rb") as stream:
                    raw = stream.read(remaining + 1)
                remaining -= len(raw)
                if remaining < 0 or len(sources) >= 2048:
                    raise ValueError("Project exceeds capture limit")
            else:
                raw = path.read_bytes()
            sources[path.relative_to(root).as_posix()] = raw
    if child_go and (
        manifest not in sources
        or any(line.lstrip().startswith(b"replace") for line in sources[manifest].splitlines())
    ):
        raise ValueError("Expected an independent Go module without replacements")
    if manifest == "go.work" and ("go.work" not in sources or "go.mod" in sources):
        raise ValueError("Expected a workspace root without a root module")
    if rust and "Cargo.lock" not in sources:
        raise ValueError("Missing Cargo.lock")
    if python and (manifest not in sources or not any(name.endswith(".py") for name in sources)):
        raise ValueError("Missing Python project inputs")
    return sources


def _probe(
    binary: Path,
    *args: str,
    cwd: Path,
    timeout: int = 2,
    request: bytes | None = None,
    env: Mapping[str, str] | None = None,
) -> bytes:
    return subprocess.run(
        [binary, *args],
        cwd=cwd,
        stdin=subprocess.DEVNULL if request is None else None,
        input=request,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=timeout,
        env={**os.environ, "CARGO_NET_OFFLINE": "true", "RUSTUP_AUTO_INSTALL": "0", **(env or {})},
    ).stdout


def _check_go_file(path: Path, *, executable: bool = True) -> None:
    if (
        path.resolve(strict=True) != path
        or not path.is_file()
        or path.stat().st_nlink != 1
        or (executable and not os.access(path, os.X_OK))
    ):
        raise ValueError("Invalid Go SDK file")


def _go_sdk(root: Path, bundle: Path) -> Path | None:
    record = bundle / "goroot"
    try:
        info = record.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 4096:
        raise ValueError("Invalid Go SDK record")
    value = record.read_bytes().decode("utf-8")
    sdk = Path(value)
    if (
        not sdk.is_absolute()
        or str(sdk) != value
        or "\n" in value
        or "\r" in value
        or sdk.resolve(strict=True) != sdk
        # A case-insensitive filesystem can spell the same project two ways.
        or any(root.samefile(parent) for parent in (sdk, *sdk.parents))
        or any(sdk.samefile(parent) for parent in root.parents)
    ):
        raise ValueError("Expected a canonical external Go SDK")
    _check_go_file(sdk / "bin" / ("go.exe" if os.name == "nt" else "go"))
    _check_go_file(sdk / "src/runtime/runtime.go", executable=False)
    return sdk


def _go_info(helper: Path, manifest: str, sdk: Path | None) -> dict[str, str] | None:
    env = {"GOROOT": str(sdk)} if sdk is not None else {}
    info = json.loads(_probe(helper, "--info", cwd=helper.parent, env=env))
    if (
        not isinstance(info, dict)
        or info.get("Protocol") != "synapse-go/1"
        or (manifest == "go.work" and info.get("Workspace") is not True)
        or not all(isinstance(info.get(k), str) and info[k] for k in ("GOOS", "GOARCH", "Compiler"))
    ):
        return None
    if sdk is not None:
        suffix = ".exe" if os.name == "nt" else ""
        go = sdk / "bin" / ("go" + suffix)
        system, arch = info["GOOS"], info["GOARCH"]
        if not system.isalnum() or not arch.isalnum():
            return None
        _check_go_file(sdk / "pkg/tool" / f"{system}_{arch}" / ("compile" + suffix))
        identity = _probe(
            go,
            "env",
            "-json",
            "GOHOSTOS",
            "GOHOSTARCH",
            "GOVERSION",
            cwd=helper.parent,
            env=dict(
                env,
                GOENV="off",
                GOFLAGS="",
                GOWORK="off",
                GOTOOLCHAIN="local",
                GOPROXY="off",
                GOSUMDB="off",
            ),
        )
        if json.loads(identity) != dict(
            GOHOSTOS=system, GOHOSTARCH=arch, GOVERSION=info["Compiler"]
        ):
            return None
    return info


def stage_go_sdk(helper: Path) -> None:
    """Pair a staged, trusted executable with the local SDK without loading a project."""
    directory = helper.parent
    go = _host_tool(directory, "go")
    root = (
        _probe(
            go,
            "env",
            "GOROOT",
            cwd=directory,
            env=dict(GOENV="off", GOFLAGS="", GOWORK="off", GOTOOLCHAIN="local", GOPROXY="off"),
        )
        .decode()
        .strip()
    )
    if not Path(root).is_absolute():
        raise ValueError("Go did not report an absolute SDK path.")
    (directory / "goroot").write_bytes(str(Path(root).resolve(strict=True)).encode())
    sdk = _go_sdk(directory, directory)
    if sdk is None or _go_info(helper, "go.mod", sdk) is None:
        raise ValueError("Go helper protocol, platform or compiler does not match the SDK.")


def _go_workspace(
    root: Path,
    helper: Path,
    *,
    manifest: str = "go.mod",
    paired: bool = False,
    sdk: Path | None = None,
) -> SemanticWorkspace | None:
    info = _go_info(helper, manifest, sdk)
    if info is None:
        return None
    build = json.dumps(
        dict(GOOS=info["GOOS"], GOARCH=info["GOARCH"], Compiler=info["Compiler"], Tags=[])
    )
    prefix = manifest.removesuffix("go.mod") if _go_entry(manifest) else ""
    module_identity = (root / prefix).stat() if prefix else None

    def inputs() -> tuple[str, dict[str, bytes]]:
        if module_identity is not None and (
            not is_trusted(root) or not os.path.samestat(module_identity, (root / prefix).stat())
        ):
            raise PermissionError("Go module grant no longer matches")
        return build, _inputs(root, manifest, paired=paired)

    return SemanticWorkspace(
        root,
        provider="go/packages",
        version=info["Compiler"],
        path_languages=("go",),
        inputs=inputs,
        produce=GoProducer(helper, describe=True, sdk=sdk, prefix=prefix).export,
    )


def _host_tool(root: Path, name: str) -> Path:
    binary = which(name)
    if (
        not binary
        or not (path := Path(binary)).is_absolute()
        or path.resolve().is_relative_to(root)
    ):
        raise ValueError("Expected external host tool")
    return path


def rust_tools(
    root: Path, analyzer: Path, decoder: Path, *, managed: bool
) -> tuple[Path, str, str]:
    for package in ("@bufbuild/protobuf", "@scip-code/scip"):
        path = decoder / "node_modules" / package / "package.json"
        if path.resolve(strict=True) != path:
            raise ValueError("Invalid SCIP decoder package")
    node = _host_tool(root, "node")
    rustc = _host_tool(root, "rustc")
    cargo = _host_tool(root, "cargo")
    # First launch after copying the analyzer and its driver can exceed two seconds on macOS.
    version = _probe(analyzer, "--version", cwd=decoder, timeout=5).decode().strip()
    if managed and version != "rust-analyzer 1.92.0 (ded5c06c 2025-12-08)":
        raise ValueError("Expected rust-analyzer 1.92.0 (ded5c06c 2025-12-08)")
    if not version.startswith("rust-analyzer ") or not version.removeprefix("rust-analyzer "):
        raise ValueError("Invalid rust-analyzer version")
    help_text = _probe(analyzer, "--help", cwd=decoder)
    if b"rust-analyzer scip" not in help_text or b"--config-path" not in help_text:
        raise ValueError("Expected rust-analyzer with SCIP and --config-path")
    _probe(
        node,
        "--input-type=module",
        "-e",
        'import {fromBinary,toJson} from "@bufbuild/protobuf"; '
        'import {IndexSchema} from "@scip-code/scip"; '
        "toJson(IndexSchema,fromBinary(IndexSchema,new Uint8Array()))",
        cwd=decoder,
    )
    _probe(cargo, "--version", cwd=decoder)
    compiler = _probe(rustc, "-vV", cwd=decoder).decode()
    target = next(
        (line[6:].strip() for line in compiler.splitlines() if line.startswith("host: ")), ""
    )
    if not target:
        raise ValueError("Missing rustc host target")
    return node, version, target


def _rust_workspace(
    root: Path, analyzer: Path, decoder: Path, *, managed: bool = False, paired: bool = False
) -> SemanticWorkspace | None:
    node, version, target = rust_tools(root, analyzer, decoder, managed=managed)
    build = json.dumps(
        dict(
            cargo=dict(
                target=target,
                cfgs=["debug_assertions"],
                allTargets=False,
                noDefaultFeatures=False,
                features=[],
                buildScripts=dict(enable=True),
            ),
            cfg=dict(setTest=False),
            procMacro=dict(enable=False),
            checkOnSave=False,
        ),
        sort_keys=True,
    )

    scratch = data_root()

    def produce(snap: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        with TemporaryDirectory(dir=scratch) as tmp:
            return RustProducer(analyzer, node, decoder, Path(tmp))(snap, sources, cancel)

    return SemanticWorkspace(
        root,
        provider="rust-analyzer",
        version=version.removeprefix("rust-analyzer "),
        path_languages=("rust",),
        inputs=lambda: (build, _inputs(root, "Cargo.toml", paired=paired)),
        produce=produce,
    )


def _restored_build(root: Path, project: str, raw: bytes, *, directory_digest: str = "") -> str:
    # MSBuild can inherit these files from outside the captured project.
    for parent in root.parents:
        for name in ("Directory.Build.props", "Directory.Build.targets"):
            try:
                (parent / name).lstat()
            except FileNotFoundError:
                continue
            raise ValueError("MSBuild settings outside workspace")
    try:
        restore = json.loads(raw)["project"]["restore"]
        frameworks = restore["originalTargetFrameworks"]
        if (
            restore["projectPath"] == str(root / project)
            and isinstance(frameworks, list)
            and len(frameworks) == 1
            and isinstance(frameworks[0], str)
            and frameworks[0]
        ):
            return json.dumps(
                dict(
                    project=project,
                    framework=frameworks[0],
                    configuration="Debug",
                    directory_digest=directory_digest,
                )
            )
    except (KeyError, TypeError) as error:
        raise ValueError("Invalid project assets") from error
    raise ValueError("Expected one restored target framework")


def roslyn_provider(dotnet: Path, helper: Path) -> str | None:
    """Check SDK discovery and protocol without opening a project."""
    info = json.loads(_probe(dotnet, str(helper), "--info", cwd=helper.parent))
    if (
        not isinstance(info, dict)
        or info.get("protocol") != RoslynCalls.protocol
        or not isinstance(info.get("provider"), str)
        or not info["provider"]
    ):
        return None
    return str(info["provider"])


def _csharp_workspace(
    root: Path, project: str, helper: Path, *, approved: bool
) -> SemanticWorkspace | None:
    assets = (Path(project).parent / "obj/project.assets.json").as_posix()
    path = root / assets
    if path.resolve(strict=True) != path or not path.is_file():
        return None
    _restored_build(root, project, path.read_bytes())
    dotnet = _host_tool(root, "dotnet").resolve()
    provider = roslyn_provider(dotnet, helper)
    if provider is None:
        return None

    def inputs() -> tuple[str, dict[str, bytes]]:
        names = hashlib.sha256()
        sources = _inputs(root, project, paired=approved, observe_names=names.update)
        build = _restored_build(root, project, sources[assets], directory_digest=names.hexdigest())
        return build, sources

    return SemanticWorkspace(
        root,
        provider="Roslyn",
        version=provider,
        path_languages=("csharp",),
        inputs=inputs,
        produce=RoslynCalls(dotnet, helper, project, describe=True).export,
    )


def _typescript_workspace(
    root: Path, helper: Path, compiler: Path, manifest: str, *, paired: bool = False
) -> SemanticWorkspace | None:
    if compiler.resolve(strict=True) != compiler or not compiler.is_file():
        return None
    node = _host_tool(root, "node").resolve()
    query = TypeScriptCalls(node, helper, compiler)
    if os.name == "posix":
        try:
            large = Project.scan(root, manifest, paired=paired).exceeds_capture_limit()
        except (EntryLimit, NestedConfig):
            large = False
        if large:
            info = _probe(node, str(helper), str(compiler), "--discover-info", cwd=helper.parent)
            if info != f"synapse-typescript/discover/1 {query.VERSION}".encode():
                return None
            return TypeScriptWorkspace(root, query, manifest, paired=paired)
    sources = _inputs(root, manifest, paired=paired, references=True)
    references = any(name.endswith("/tsconfig.json") for name in sources)
    texts = {name: raw.decode() for name, raw in sources.items()}
    info = _probe(
        node,
        str(helper),
        str(compiler),
        "--info",
        cwd=helper.parent,
        request=query.request(root, texts),
    )
    if info != (b"synapse-typescript/3" if references else b"synapse-typescript/2"):
        return None
    return SemanticWorkspace(
        root,
        provider="TypeScript",
        version=query.VERSION,
        path_languages=TS_LANGUAGES,
        inputs=lambda: (manifest, _inputs(root, manifest, paired=paired, references=references)),
        produce=query.export,
    )


def _python_workspace(root: Path, server: Path, *, paired: bool) -> SemanticWorkspace | None:
    package = server.parent
    cli = package / "index.js"
    for path in (cli, package / "package.json", package / "dist/pyright-langserver.js"):
        if path.resolve(strict=True) != path or not path.is_file():
            return None
    node = _host_tool(root, "node").resolve()
    query = PyrightCalls(node, server)
    manifest = "pyrightconfig.json"
    query.preflight(root, _inputs(root, manifest, paired=paired))
    if (
        _probe(node, str(cli), "--version", cwd=package).decode().strip()
        != f"pyright {query.VERSION}"
    ):
        return None
    return SemanticWorkspace(
        root,
        provider="Pyright",
        version=query.VERSION,
        path_languages=("python",),
        inputs=lambda: (sys.executable, _inputs(root, manifest, paired=paired)),
        produce=query,
    )


def _active_bundle(store: Path) -> Path | None:
    """Only an absent pointer permits the fixed layout."""
    if store.resolve() != store:
        raise ValueError("Invalid host tool directory")
    pointer = store / "active"
    try:
        mode = pointer.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError("Invalid tool pointer")
    with pointer.open("rb") as stream:
        name = stream.read(3)
    if name not in (b"v1", b"v2"):
        raise ValueError("Invalid tool selection")
    bundle = store / name.decode("ascii")
    if bundle.resolve(strict=True) != bundle or not bundle.is_dir():
        raise ValueError("Invalid tool bundle")
    return bundle


def jvm_workspace(root: Path, selection: tuple[str, ...]) -> SemanticWorkspace:
    """Revalidate the approved files without discovering new sources or tools."""
    family, executable, home, digest, *sources = selection
    if not sources or not is_trusted(root):
        raise ValueError("Expected trusted JVM sources.")
    java = Path(executable)
    helpers = data_root() / "backends"
    if family == "java":
        return javac_workspace(
            root,
            java=java,
            helper=helpers / "java/SynapseJavac.class",
            helper_digest=digest,
            sources=tuple(sources),
        )
    if family != "kotlin" or not home:
        raise ValueError("Invalid JVM selection.")
    return kotlin_workspace(
        root,
        java=java,
        kotlin_home=Path(home),
        plugin=helpers / "kotlin/synapse-kotlin.jar",
        plugin_sha256=digest,
        caller=sources[0],
        extra_callers=tuple(sources[1:]),
    )


def project_workspace(root: Path) -> SemanticWorkspace | None:
    """The host supplies a canonical root. Project files can only narrow that grant."""
    if not is_trusted(root):
        return None
    try:
        selection = saved_jvm(root)
        if selection is not None:
            return jvm_workspace(root, selection)
        manifest = _manifest(root)
        if manifest is None or manifest == "go.work":
            return None
        workspace = _provider(root, manifest)
        return workspace if is_trusted(root) else None
    except (OSError, RuntimeError, ValueError):
        return None


def approved_workspace(
    root: Path,
    manifests: tuple[str, ...],
    *,
    monitors: tuple[SemanticWorkspace, ...] = (),
) -> PathOwners | None:
    """Reserve explicitly approved scopes before probing tools on one trusted root."""
    if (
        not is_trusted(root)
        or not root.is_absolute()
        or not isinstance(manifests, tuple)
        or not (manifests or monitors)
        or not valid_manifest_selection(manifests)
    ):
        return None
    try:
        if root.resolve(strict=True) != root or not root.is_dir():
            return None
        identity = root.stat()

        def still_trusted() -> bool:
            return is_trusted(root) and os.path.samestat(identity, root.stat())

        if manifests and _go_entry(manifests[0]):
            if monitors:
                return None
            directories = set(os.listdir(root))
            modules: dict[str, SemanticWorkspace | None] = {}
            for entry in manifests:
                if not still_trusted():
                    return None
                directory = entry.split("/")[0]
                modules[directory] = None
                try:
                    if directory in directories and _manifest(root, only=entry) is not None:
                        modules[directory] = _provider(root, entry, paired=True)
                except (OSError, RuntimeError):
                    continue
            return PathOwners(root, {}, go_modules=modules) if still_trusted() else None

        claims: list[tuple[tuple[str, ...], str | SemanticWorkspace]] = []
        for name in manifests:
            family = project_manifest_family(name)
            claims.append((TS_LANGUAGES if family == "typescript" else (family,), name))
        for monitor in monitors:
            if (
                monitor.root != root
                or not os.path.samestat(identity, monitor._identity)
                or not monitor.path_languages
                or not all(monitor.path_languages)
            ):
                return None
            claims.append((monitor.path_languages, monitor))

        counts = Counter(language for languages, _ in claims for language in languages)
        owners: dict[str, SemanticWorkspace | None] = dict.fromkeys(counts)
        for languages, candidate in claims:
            if any(counts[language] > 1 for language in languages):
                continue
            if isinstance(candidate, str):
                if not still_trusted():
                    return None
                if _manifest(root, only=candidate) is None:
                    continue
                host = _provider(root, candidate, paired=True)
                if host is None or not os.path.samestat(identity, host._identity):
                    continue
            else:
                host = candidate
            owners.update(dict.fromkeys(languages, host))
        return PathOwners(root, owners) if still_trusted() else None
    except (OSError, RuntimeError, ValueError):
        return None


def project_helper_paths(
    data: Path, family: str, *, workspace: Path | None = None
) -> tuple[Path, Path | None]:
    """Locate the helper and optional managed bundle without probing or granting trust."""
    if family not in _MANIFEST_FAMILIES.values() and family != "csharp":
        raise ValueError("Unknown project family")
    store = data / "managed" / family
    if workspace is not None and (
        store.is_relative_to(workspace) or workspace.is_relative_to(store)
    ):
        raise ValueError("The workspace and managed tool directory must not overlap.")
    bundle = _active_bundle(store)
    if family == "python":
        helper = (bundle or data / "pyright") / "langserver.index.js"
    elif family == "typescript":
        helper = (bundle or data) / "typescript" / "calls.cjs"
    elif family == "csharp":
        helper = (bundle or data / "roslyn") / "RoslynProject.dll"
    else:
        name = "synapse-go" if family == "go" else "rust-analyzer"
        helper = (bundle or data / "bin") / (name + (".exe" if os.name == "nt" else ""))
        if family == "rust" and bundle and not helper.exists(follow_symlinks=False):
            helper = bundle / "bin" / helper.name
    return helper, bundle


def _provider(root: Path, manifest: str, *, paired: bool = False) -> SemanticWorkspace | None:
    try:
        data = data_root()
        family = project_manifest_family(manifest)
        helper, bundle = project_helper_paths(data, family, workspace=root)
        if family == "csharp" and bundle:
            # Roslyn --info can succeed without the host needed to open a project.
            host = (
                bundle / "BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll"
            )
            if host.resolve(strict=True) != host or not host.is_file():
                return None
        if (
            helper.is_relative_to(root)
            or helper.resolve(strict=True) != helper
            or not helper.is_file()
        ):
            return None
        if family == "go":
            sdk = _go_sdk(root, bundle) if bundle is not None else None
            return _go_workspace(root, helper, manifest=manifest, sdk=sdk, paired=paired)
        if family == "python":
            return _python_workspace(root, helper, paired=paired)
        if family == "typescript":
            package = helper.parent / "node_modules/typescript"
            if bundle:
                package = helper.parent
                metadata = package / "package.json"
                if metadata.resolve(strict=True) != metadata or not metadata.is_file():
                    return None
                info = json.loads(metadata.read_bytes())
                if (
                    not isinstance(info, dict)
                    or info.get("name") != "typescript"
                    or info.get("version") != TypeScriptCalls.VERSION
                ):
                    return None
            return _typescript_workspace(
                root, helper, package / "lib/typescript.js", manifest, paired=paired
            )
        if family == "csharp":
            return _csharp_workspace(root, manifest, helper, approved=paired)
        return _rust_workspace(
            root, helper, (bundle or data) / "scip", managed=bundle is not None, paired=paired
        )
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return None
