"""Command-line entry point for Synapse."""

import json
import os
import shutil
import stat
import sys
from argparse import SUPPRESS, ArgumentParser, Namespace
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path

from synapse import __version__
from synapse.cli import updates
from synapse.cli.adapters import (
    InstructionInstallResult,
    SkillInstallResult,
    adapter_choices,
    get_adapter,
    install_global_instruction,
    install_global_skill,
    install_instruction_snippet,
    install_project_skill,
    remove_global_instruction,
    remove_global_skill,
    remove_instruction_snippet,
    remove_project_skill,
    resolve_global_skill_path,
    resolve_project_skill_path,
)
from synapse.cli.backend import (
    CLIENT_COMMANDS,
    install_go,
    install_java,
    install_kotlin,
    install_package,
    install_release,
    install_typescript,
    kotlin_home,
    kotlin_plugin,
    list_backends,
    preview_backend_install,
    start_backend,
)
from synapse.cli.backend_paths import find_java_executable, find_java_helper, find_sourcekit_lsp
from synapse.cli.cache import add_cache_parser, maybe_offer_cleanup
from synapse.cli.config import build_config_parser
from synapse.cli.doctor import format_report, has_failures, report_to_json, run_doctor
from synapse.cli.grammars import LanguagePackError, install_grammars, missing_grammars
from synapse.cli.hooks import (
    codec_choices,
    install_hook,
    remove_hook,
    run_hook,
)
from synapse.cli.ignore import build_ignore_parser
from synapse.cli.installer import (
    InstallResult,
    agents_sharing_skill,
    config_has_mcp_server,
    install_mcp_server,
    resolve_config_path,
    standalone_mcp_config,
    uninstall_global_mcp_server,
    uninstall_mcp_server,
)
from synapse.cli.navigation import add_navigation_parsers
from synapse.core.indexing import IndexStats, index_workspace
from synapse.core.languages import LANGUAGES
from synapse.core.languages.grammars import GrammarNotInstalledError
from synapse.core.lifecycle import (
    WorkspaceNotReadyError,
    ensure_workspace,
    repair_running_watch,
    workspace_status_payload,
)
from synapse.core.semantics import ClangPackage, DartPackage, LuaPackage, PhpPackage, SwiftPackage
from synapse.core.trust import (
    is_trusted,
    persistent_trust,
    saved_jvm,
    set_jvm,
    set_workspace_trust,
    workspace_argument,
)
from synapse.core.watch import (
    SemanticWorkspace,
    javac_workspace,
    jvm_workspace,
    kotlin_workspace,
    valid_manifest_selection,
)
from synapse.core.watch.daemon import (
    WatchDaemonError,
    ensure_watch_daemon,
    wait_for_watch_to_stop,
)
from synapse.core.watch.state import watch_status_payload
from synapse.core.watch.supervisor import request_watch_stop, run_watch_foreground
from synapse.core.workspace import (
    db_path,
    detect_workspace_root,
    logs_dir,
    metadata_path,
    normalize_workspace_path,
    read_metadata,
    require_workspace_path,
)
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import run


def _detect_workspace_root(start: Path) -> Path:
    return detect_workspace_root(start)


def _print_index_summary(stats: IndexStats) -> None:
    print("Synapse index updated.")
    print()
    print(f"Workspace: {stats.workspace_path}")
    print(f"Indexed files: {stats.indexed_files}")
    print(f"Skipped files: {stats.skipped_files}")
    print(f"Removed files: {stats.removed_files}")
    if stats.failed_files:
        print(f"Failed files: {stats.failed_files}")
    print(f"Stored files: {stats.total_files}")
    print(f"Stored symbols: {stats.total_symbols}")
    languages = ", ".join(stats.languages) if stats.languages else "none"
    print(f"Languages: {languages}")
    if stats.indexed_files == 0 and stats.skipped_files > 0:
        print()
        print("No files changed; reused the existing index. Use --force to rebuild it.")


def _handle_index(args: Namespace) -> int:
    stats = index_workspace(args.path, force=args.force)
    _print_index_summary(stats)
    return 0


def _handle_grammars_install(_args: Namespace) -> int:
    print("Preparing tree-sitter grammars...")
    grammar_names = install_grammars()
    print(f"Installed and verified {len(grammar_names)} grammars.")
    return 0


def _handle_install(args: Namespace) -> int:
    adapter = get_adapter(args.agent)
    grammar_names = missing_grammars()
    if grammar_names and args.offline:
        msg = (
            f"{len(grammar_names)} supported tree-sitter grammars are missing. "
            "Rerun without --offline or run 'synapse grammars install'."
        )
        raise ValueError(msg)
    anchor = Path.cwd()
    config_preview = None
    if adapter.mcp.user is not None:
        config_preview = install_mcp_server(
            args.agent,
            anchor,
            scope="user",
            force=args.force,
            dry_run=True,
            portable=True,
        )
    instruction_preview = None
    if adapter.global_instructions is not None:
        instruction_preview = install_global_instruction(
            args.agent,
            force=args.force,
            dry_run=True,
        )
    skill_preview = None
    if not args.no_skill and adapter.global_skill is not None:
        skill_preview = install_global_skill(
            args.agent,
            force=args.force,
            dry_run=True,
        )
    if args.dry_run:
        config_result = config_preview
        instruction_result = instruction_preview
        skill_result = skill_preview
    else:
        if grammar_names:
            print(f"Installing {len(grammar_names)} missing tree-sitter grammars...")
            install_grammars()
        config_result = None
        if adapter.mcp.user is not None:
            config_result = install_mcp_server(
                args.agent,
                anchor,
                scope="user",
                force=args.force,
                portable=True,
            )
        instruction_result = None
        if adapter.global_instructions is not None:
            instruction_result = install_global_instruction(args.agent, force=args.force)
        skill_result = None
        if not args.no_skill and adapter.global_skill is not None:
            skill_result = install_global_skill(args.agent, force=args.force)

    hook_result = None
    if adapter.hook is not None and not args.no_hook:
        hook_result = install_hook(args.agent, dry_run=args.dry_run)

    heading = "Synapse global install preview." if args.dry_run else "Synapse installed globally."
    print(heading)
    print()
    if args.dry_run:
        grammar_status = (
            f"would install {len(grammar_names)} missing parsers"
            if grammar_names
            else "local cache is ready"
        )
        print(f"Grammars: {grammar_status}")
    else:
        print("Grammars: local cache is ready")
    if config_result is None:
        print(f"MCP config: not supported globally by {adapter.display_name}")
    else:
        print(f"MCP config: {config_result.path} ({config_result.action})")
    if instruction_result is None:
        print(f"Global instructions: not supported by {adapter.display_name}")
    else:
        print(f"Global instructions: {instruction_result.path} ({instruction_result.status})")
    if skill_result is None:
        skipped = "skipped" if adapter.global_skill is not None else "not supported"
        print(f"Global skill: {skipped}")
    else:
        print(f"Global skill: {skill_result.path} ({skill_result.status})")
    if hook_result is not None:
        print(f"{adapter.display_name} hook: {hook_result.path} ({hook_result.status})")
    if not args.dry_run:
        print()
        print(f"Restart {adapter.display_name} once to load Synapse.")
    _print_project_override_warning(args.agent)
    return 0


def _print_project_override_warning(agent: str) -> None:
    adapter = get_adapter(agent)
    if adapter.mcp.project is None:
        return
    workspace_root = _detect_workspace_root(Path.cwd())
    if not config_has_mcp_server(agent, workspace_root, scope="project"):
        return
    project_config = resolve_config_path(adapter, workspace_root, "project")
    print()
    print(f"Project-scoped Synapse config detected at {project_config}.")
    print("It remains unchanged and takes precedence over the global integration.")
    print(
        "After verifying the global install, remove the project setup with: "
        f"synapse uninstall {agent} --path {workspace_root} --scope project"
    )


def _handle_init(args: Namespace) -> int:
    workspace_root = _detect_workspace_root(require_workspace_path(args.path))
    grammar_names = missing_grammars()
    if grammar_names and args.offline:
        msg = (
            f"{len(grammar_names)} supported tree-sitter grammars are missing. "
            "Rerun without --offline or run 'synapse grammars install'."
        )
        raise ValueError(msg)
    if args.dry_run:
        current = workspace_status_payload(workspace_root)
        print("Synapse workspace initialization preview (no changes made).")
        print()
        print(f"Workspace: {workspace_root}")
        print(f"Current state: {current['state']}")
        if grammar_names:
            print(f"Grammars: would install {len(grammar_names)} missing parsers")
        else:
            print("Grammars: local cache is ready")
        print("Index and daemon: would ensure ready")
        return 0

    result = ensure_workspace(
        workspace_root,
        offline=args.offline,
        force=args.force,
    )
    payload = result.to_payload()
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(f"Synapse workspace {result.action}: {result.workspace_path}")
        print(f"Index: {result.index['files']} files, {result.index['symbols']} symbols")
        print(f"Watch daemon: running (pid {result.daemon['pid']})")
    return 0


def _format_workspace_status(payload: dict[str, object]) -> str:
    daemon = payload["daemon"]
    assert isinstance(daemon, dict)
    runtime = payload["runtime"]
    assert isinstance(runtime, dict)
    editable = runtime["editable"]
    lines = [
        "Synapse workspace status",
        "",
        f"Workspace: {payload['workspace_path']}",
        f"State: {payload['state']}",
        f"Initialized: {payload['initialized']}",
        f"Daemon running: {daemon['running']}",
        f"Daemon degraded: {daemon['degraded']}",
        "",
        f"Synapse version: {runtime['package_version']}",
        f"Loaded from: {runtime['package_location']}",
        f"Editable install: {'unknown' if editable is None else editable}",
    ]
    return "\n".join(lines) + "\n"


def _handle_status(args: Namespace) -> int:
    workspace_root = _detect_workspace_root(require_workspace_path(args.path))
    payload = workspace_status_payload(workspace_root)
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(_format_workspace_status(payload), end="")
    return 0


def _print_legacy_codex_config_warning(
    agent: str,
    workspace_root: Path,
    scope: str,
) -> None:
    adapter = get_adapter(agent)
    if not adapter.warn_legacy_user_config or scope != "project":
        return
    if not config_has_mcp_server(agent, workspace_root, scope="user"):
        return
    legacy_path = resolve_config_path(adapter, workspace_root, "user")
    print()
    print(
        f"Legacy user-scoped {adapter.display_name} config detected at {legacy_path}; "
        "it was not removed."
    )
    print(
        "After verifying the project config, remove it with: "
        f"synapse uninstall {agent} --path {workspace_root} --scope user --keep-instructions"
    )


def _project_guidance(
    args: Namespace, workspace_root: Path, *, dry_run: bool
) -> tuple[InstructionInstallResult | None, SkillInstallResult | None]:
    adapter = get_adapter(args.agent)
    instructions_result = None
    if not args.no_instructions and adapter.project_instructions is not None:
        instructions_result = install_instruction_snippet(
            args.agent,
            workspace_root,
            output_path=args.instructions_output,
            force=args.force,
            dry_run=dry_run,
        )
    skill_result = None
    if not args.no_skill and adapter.project_skill is not None:
        skill_result = install_project_skill(
            args.agent, workspace_root, force=args.force, dry_run=dry_run
        )
    return instructions_result, skill_result


def _print_setup_preview(
    args: Namespace,
    workspace_root: Path,
    grammar_names: tuple[str, ...],
    scope: str,
    config: InstallResult,
    instructions: InstructionInstallResult | None,
    skill: SkillInstallResult | None,
) -> None:
    adapter = get_adapter(args.agent)
    print("Synapse setup preview (no changes made).")
    print()
    print(f"Workspace: {workspace_root}")
    if grammar_names:
        print(f"Grammars: would install {len(grammar_names)} missing parsers")
    else:
        print("Grammars: local cache is ready")
    print("Index: would initialize or update")
    print(f"MCP config: {config.path} ({config.action})")
    if adapter.project_instructions is None:
        print(f"Instructions: not supported by {adapter.display_name}")
    elif instructions is None:
        print("Instructions: skipped by --no-instructions")
    else:
        print(f"Instructions: {instructions.path} ({instructions.status})")
    if adapter.project_skill is None:
        print(f"Skill: not supported by {adapter.display_name}")
    elif skill is None:
        print("Skill: skipped by --no-skill")
    else:
        print(f"Skill: {skill.path} ({skill.status})")
    print("Watch daemon: would ensure a healthy detached process")
    print("Doctor: would validate the completed installation")
    _print_legacy_codex_config_warning(args.agent, workspace_root, scope)


def _handle_setup(args: Namespace) -> int:
    workspace_root = _detect_workspace_root(require_workspace_path(args.path))
    adapter = get_adapter(args.agent)
    if adapter.mcp.project is None:
        msg = (
            f"{adapter.display_name} does not support project-scope MCP config; "
            f"run 'synapse install {adapter.id}' to configure it globally."
        )
        raise ValueError(msg)
    scope = args.scope or adapter.default_scope
    grammar_names = missing_grammars()
    if grammar_names and args.offline:
        msg = (
            f"{len(grammar_names)} supported tree-sitter grammars are missing. "
            "Rerun without --offline or run 'synapse grammars install'."
        )
        raise ValueError(msg)
    instructions, skill = _project_guidance(args, workspace_root, dry_run=True)
    config_preview = install_mcp_server(
        args.agent, workspace_root, scope=scope, force=args.force, dry_run=True
    )
    if args.dry_run:
        _print_setup_preview(
            args, workspace_root, grammar_names, scope, config_preview, instructions, skill
        )
        return 0
    if args.write_instructions:
        print(
            "warning: --write-instructions is deprecated; setup installs instructions by default.",
            file=sys.stderr,
        )

    if grammar_names:
        print(f"Installing {len(grammar_names)} missing tree-sitter grammars...")
        install_grammars()
    else:
        print("Tree-sitter grammar cache is ready.")

    repair = repair_running_watch(workspace_root)
    if repair:
        print(f"Index: {repair}")
        metadata = read_metadata(workspace_root)
        detected = metadata.languages if metadata else []
    else:
        detected = index_workspace(workspace_root).languages
    config_result = install_mcp_server(
        args.agent,
        workspace_root,
        scope=scope,
        force=args.force,
    )
    instructions_result, skill_result = _project_guidance(args, workspace_root, dry_run=False)
    watch_status = ensure_watch_daemon(workspace_root)

    print()
    print("Synapse workspace initialized.")
    print()
    print(f"Workspace: {workspace_root}")
    print(f"Index storage: {db_path(workspace_root)}")
    print(f"Metadata: {metadata_path(workspace_root)}")
    print(f"Logs: {logs_dir(workspace_root)}")
    print(f"Detected languages: {', '.join(detected) or 'none'}")
    print(f"MCP config: {config_result.path} ({config_result.action})")
    if instructions_result is not None:
        print(f"Repository instructions: {instructions_result.path} ({instructions_result.status})")
    else:
        print("Repository instructions: skipped")
    if skill_result is not None:
        print(f"Repository skill: {skill_result.path} ({skill_result.status})")
    print(f"Watch daemon: running via {watch_status.backend} (pid {watch_status.pid})")
    _print_legacy_codex_config_warning(args.agent, workspace_root, scope)

    report = run_doctor(
        workspace_root,
        agent=args.agent,
        scope=scope,
        project_instruction_path=instructions_result.path if instructions_result else None,
        skip_instructions=instructions_result is None,
    )
    print()
    print(format_report(report), end="")
    if has_failures(report):
        return 1
    print()
    print("Synapse setup complete.")
    return 0


def _jvm_directory_sources(root: Path, name: str, suffix: str = ".java") -> tuple[str, ...]:
    """Freeze the approved subtree at selection time."""
    relative = Path(name)
    if (
        relative.anchor
        or ".." in relative.parts
        or not relative.parts
        or relative.as_posix() != name
    ):
        raise ValueError("Expected a workspace-relative JVM source directory")
    sources = []
    pending = [root / relative]
    while pending:
        folder = pending.pop()
        if folder.resolve(strict=True) != folder or folder.is_junction():
            raise ValueError("Linked JVM directory")
        for path in folder.iterdir():
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode) or path.is_junction():
                raise ValueError("Linked JVM input")
            if stat.S_ISDIR(mode):
                pending.append(path)
            elif path.suffix == suffix:
                if not stat.S_ISREG(mode):
                    raise ValueError("Expected a regular JVM file")
                sources.append(path.relative_to(root).as_posix())
    if not sources:
        raise ValueError("Empty JVM source directory")
    return tuple(sorted(sources))


def _serve_swift(root: Path, binary: Path | None, profile: ToolProfile) -> int:
    trusted = is_trusted(root)
    sourcekit = (binary or find_sourcekit_lsp(root)) if trusted else None
    if sourcekit is None:
        hint = (
            "Pass --swift-sourcekit-lsp PATH to a trusted external executable."
            if trusted
            else "Check SYNAPSE_TRUSTED_WORKSPACE and root."
        )
        print(f"Structural navigation only. {hint}", file=sys.stderr)
    else:
        try:
            SwiftPackage.capture(root, sourcekit)
        except (OSError, RuntimeError, ValueError):
            print(
                "Structural navigation only. Check the Swift package and the external "
                "--swift-sourcekit-lsp executable.",
                file=sys.stderr,
            )
            sourcekit = None

    # A generated .synapseignore would invalidate the Swift-only input directory.
    key = "SYNAPSE_NO_IGNORE_BOOTSTRAP"
    previous = os.environ.get(key)
    os.environ[key] = "1"
    try:
        run(
            workspace_path=root,
            profile=profile,
            available_update=updates.startup_notice(),
            approved_manifests=(),
            sourcekit_lsp=sourcekit,
        )
    finally:
        if previous is None:
            del os.environ[key]
        else:
            os.environ[key] = previous
    return 0


def _select_jvm(args: Namespace) -> int:
    root = workspace_argument(args.workspace)
    family = args.family
    sources = tuple(args.sources)
    try:
        if os.name != "posix" or not persistent_trust(root) or not is_trusted(root):
            raise ValueError("Use synapse trust DIR first. Saved JVM sources require POSIX.")
        if family in ("clear", "status"):
            if sources:
                raise ValueError("Do not supply sources for status or clear.")
            if family == "status":
                selection = saved_jvm(root)
                if selection is None:
                    print("No saved JVM selection.")
                else:
                    family, java_path, sdk, pin, *files = selection
                    print(f"{family} | java {java_path} | helper SHA256 {pin}")
                    if sdk:
                        print(f"Kotlin home: {sdk}")
                    print(*files, sep="\n")
                return 0
            set_jvm(root, None)
            print("Cleared JVM selection. Restart connected servers.")
            return 0
        if not sources:
            raise ValueError("Supply workspace-relative source files or one JVM source directory.")
        if len(sources) == 1 and (root / sources[0]).is_dir():
            sources = _jvm_directory_sources(
                root, sources[0], ".java" if family == "java" else ".kt"
            )
        java = find_java_executable(root)
        home = kotlin_home() if family == "kotlin" else None
        if java is None or (family == "kotlin" and home is None):
            raise ValueError(f"Check runtime paths with synapse backend list {family}.")
        helper = find_java_helper(root) if family == "java" else kotlin_plugin()
        if helper is None or not helper.is_file() or helper.resolve() != helper:
            raise ValueError(f"Run synapse backend install {family} first.")
        digest = sha256(helper.read_bytes()).hexdigest()
        selection = (family, str(java), str(home or ""), digest, *sources)
        jvm_workspace(root, selection)
        set_jvm(root, selection)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Cannot select JVM sources: {exc}") from exc
    print(f"Selected {len(sources)} {family} sources for {root}. Restart connected servers.")
    return 0


def _handle_trust(args: Namespace) -> int:
    action = args.action
    path = args.path
    if not action and path in ("status", "revoke"):
        action, path = path, args.directory or "."
    elif args.directory:
        raise ValueError("Choose one workspace directory.")
    if path == "" or (path is None and not action):
        raise ValueError("Explicitly choose a directory, e.g. synapse trust .")
    try:
        root = workspace_argument(path or ".")
        if action != "status":
            set_workspace_trust(root, revoke=action == "revoke")
        saved = persistent_trust(root)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"Cannot access workspace trust: {exc}") from exc
    print(f"Persistent trust: {'trusted' if saved else 'untrusted'} ({root})")
    if "SYNAPSE_TRUSTED_WORKSPACE" in os.environ:
        session = "trusted" if is_trusted(root) else "untrusted"
        print(f"Session override (SYNAPSE_TRUSTED_WORKSPACE): {session}")
    if action != "status":
        print("Restart Synapse servers. Active project tools may keep running until then.")
    return 0


def _handle_serve(args: Namespace) -> int:
    approved = tuple(sorted(args.approve_manifest)) if args.approve_manifest else None
    if approved and not valid_manifest_selection(approved):
        raise ValueError(
            "Use --approve-manifest once per family or for up to two sibling Go modules."
        )
    if (
        approved
        and not args.workspace
        and (
            len(approved) == 1
            or "go.work" in approved
            or any(name.endswith((".csproj", "/go.mod")) for name in approved)
        )
    ):
        raise ValueError("Use --workspace with this --approve-manifest selection.")
    monitors: tuple[SemanticWorkspace, ...] = ()
    directories = args.java_source_dir or []
    selection = args.java_source or directories
    java = args.java_executable or args.java_helper or selection
    mixed = (args.kotlin_caller, args.kotlin_target, args.kotlin_jar)
    sources = args.kotlin_source
    kotlin = sources or args.kotlin_plugin or any(item is not None for item in mixed)
    php_dirs = args.php_source_dir or []
    selected = [
        (provider, tool, source, binary, files)
        for provider, tool, source, binary, files in (
            (DartPackage, "--dart", "--dart-source", args.dart, args.dart_source),
            (LuaPackage, "--lua-ls", "--lua-source", args.lua_ls, args.lua_source),
            (ClangPackage, "--clangd", "--clang-source", args.clangd, args.clang_source),
        )
        if binary or files
    ]
    if (
        args.workspace
        and (selected or java or kotlin or args.phpantom or hasattr(args, "swift_sourcekit_lsp"))
        and str(workspace_argument(args.workspace)) != str(require_workspace_path(args.workspace))
    ):
        raise ValueError("Use an unlinked workspace for explicit project tools.")
    if selected:
        provider, tool, source, binary, files = selected[0]
        if (
            not args.workspace
            or len(selected) != 1
            or not binary
            or not files
            or args.phpantom
            or args.php_source
            or php_dirs
            or java
            or kotlin
            or approved
            or hasattr(args, "swift_sourcekit_lsp")
        ):
            raise ValueError(f"Use --workspace, {tool} PATH and repeated {source} FILE.")
        root = require_workspace_path(args.workspace)
        try:
            package = provider.capture(root, binary, tuple(files))
        except (OSError, RuntimeError, ValueError):
            print(
                f"Structural navigation only. Check SYNAPSE_TRUSTED_WORKSPACE, {tool}, "
                f"grammar and {source} files on POSIX.",
                file=sys.stderr,
            )
            package = None
        run(
            workspace_path=root,
            profile=ToolProfile(args.profile),
            approved_manifests=(),
            available_update=updates.startup_notice(),
            clangd=package if isinstance(package, ClangPackage) else None,
            dart=package if isinstance(package, DartPackage) else None,
            lua=package if isinstance(package, LuaPackage) else None,
        )
        return 0
    if args.phpantom or args.php_source or php_dirs:
        if (
            not args.workspace
            or not args.phpantom
            or len(php_dirs) > 1
            or bool(args.php_source) == bool(php_dirs)
            or java
            or kotlin
            or approved
            or hasattr(args, "swift_sourcekit_lsp")
        ):
            raise ValueError(
                "Use --workspace, --phpantom PATH and either --php-source-dir DIR "
                "or repeated --php-source FILE."
            )
        root = require_workspace_path(args.workspace)
        try:
            php = PhpPackage.capture(
                root,
                args.phpantom,
                tuple(args.php_source or ()),
                source_dir=php_dirs[0] if php_dirs else None,
            )
        except (OSError, RuntimeError, ValueError):
            print(
                "Structural navigation only. Check SYNAPSE_TRUSTED_WORKSPACE, --phpantom, "
                "PHP grammar and PSR-4 sources on POSIX.",
                file=sys.stderr,
            )
            php = None
        run(
            workspace_path=root,
            profile=ToolProfile(args.profile),
            approved_manifests=(),
            available_update=updates.startup_notice(),
            php=php,
        )
        return 0
    if kotlin:
        if (
            not args.kotlin_plugin
            or (not sources and not all(mixed))
            or (sources and any(item is not None for item in mixed))
            or not args.workspace
            or java
            or approved
            or hasattr(args, "swift_sourcekit_lsp")
        ):
            raise ValueError(
                "Use --workspace and --kotlin-plugin with either repeated --kotlin-source "
                "or --kotlin-caller, --kotlin-target and --kotlin-jar."
            )
        approved = ()
        root = require_workspace_path(args.workspace)
        try:
            if os.name != "posix" or not is_trusted(root):
                raise ValueError("Expected a trusted workspace on POSIX.")
            executable = find_java_executable(root)
            home = kotlin_home()
            archive = Path(args.kotlin_jar[0]) if args.kotlin_jar else None
            if not executable or not home or (archive and archive.is_relative_to(root)):
                raise ValueError("Expected external tools and archive.")
            monitors = (
                kotlin_workspace(
                    root,
                    java=executable,
                    kotlin_home=home,
                    plugin=Path(args.kotlin_plugin[0]),
                    plugin_sha256=args.kotlin_plugin[1],
                    caller=sources[0] if sources else args.kotlin_caller,
                    extra_callers=tuple(sources[1:]) if sources else (),
                    source=args.kotlin_target[0] if archive else "",
                    source_sha256=args.kotlin_target[1] if archive else "",
                    classpath=(archive,) if archive else (),
                    origin=archive,
                    archive_sha256=args.kotlin_jar[1] if archive else "",
                ),
            )
        except (OSError, RuntimeError, ValueError):
            print(
                "Structural navigation only. Check SYNAPSE_TRUSTED_WORKSPACE, JAVA_HOME, "
                "KOTLIN_HOME, Kotlin inputs and SHA-256 approvals on POSIX.",
                file=sys.stderr,
            )
    elif hasattr(args, "swift_sourcekit_lsp"):
        if not args.workspace or java or approved:
            raise ValueError(
                "--swift-sourcekit-lsp requires --workspace without Java or --approve-manifest."
            )
        return _serve_swift(
            require_workspace_path(args.workspace),
            args.swift_sourcekit_lsp,
            ToolProfile(args.profile),
        )
    if java:
        if len(directories) > 1 or (directories and args.java_source):
            raise ValueError("Use one --java-source-dir or repeat --java-source, never both.")
        if approved or not args.workspace or not selection:
            raise ValueError(
                "Java requires --workspace and either "
                "--java-source-dir or --java-source. Omit --approve-manifest."
            )
        # An empty approval disables automatic selection even when Java is unavailable.
        approved = ()
        root = require_workspace_path(args.workspace)
        if not is_trusted(root):
            print(
                "Structural navigation only. Check SYNAPSE_TRUSTED_WORKSPACE and root.",
                file=sys.stderr,
            )
        else:
            executable = args.java_executable or find_java_executable(root)
            helper = args.java_helper or find_java_helper(root)
            if executable is None or helper is None:
                hints = []
                if executable is None:
                    hints.append("Set JAVA_HOME or pass --java-executable PATH.")
                if helper is None:
                    hints.append("Run 'synapse backend install java' or pass --java-helper PATH.")
                print("Structural navigation only.", *hints, file=sys.stderr)
            else:
                try:
                    monitor = javac_workspace(
                        root,
                        java=executable,
                        helper=helper,
                        sources=(
                            _jvm_directory_sources(root, directories[0])
                            if directories
                            else tuple(args.java_source)
                        ),
                    )
                except (OSError, RuntimeError, ValueError):
                    print(
                        "Structural navigation only. Check Java sources, --java-executable "
                        "and --java-helper. Rebuild with 'synapse backend install java' "
                        "if the JDK changed.",
                        file=sys.stderr,
                    )
                else:
                    monitors = (monitor,)
    run(
        workspace_path=args.workspace,
        profile=ToolProfile(args.profile),
        available_update=updates.startup_notice(),
        approved_manifests=approved,
        approved_monitors=monitors,
    )
    return 0


def _format_watch_status(payload: dict[str, object]) -> str:
    lines = ["Synapse watch status", "", f"Workspace: {payload['workspace_path']}"]
    lines.append(f"Running: {payload['running']}")
    lines.append(f"Backend: {payload['backend']}")
    lines.append(f"PID: {payload['pid']}")
    lines.append(f"Pending: {payload['pending']}")
    lines.append(f"Last full sweep: {payload['last_full_sweep_ts']}")
    lines.append(f"Staleness seconds: {payload['staleness_seconds']}")
    lines.append(f"Errors: {payload['errors_count']}")
    return "\n".join(lines) + "\n"


def _handle_watch_start(args: Namespace) -> int:
    workspace_root = require_workspace_path(args.workspace)
    if args.foreground:
        run_watch_foreground(
            workspace_root,
            poll_interval_s=args.poll_interval,
            once=args.once,
        )
        return 0
    if args.once:
        print("synapse watch start --once requires --foreground.", file=sys.stderr)
        return 2
    status = ensure_watch_daemon(
        workspace_root, poll_interval_s=args.poll_interval, automatic=False
    )
    print(f"Synapse watch daemon is running for {workspace_root} (pid {status.pid}).")
    return 0


def _handle_watch_stop(args: Namespace) -> int:
    workspace_root = normalize_workspace_path(args.workspace)
    status = request_watch_stop(workspace_root)
    if status.running:
        print(f"Synapse watch daemon stop requested for {workspace_root}.")
    else:
        print(f"Synapse watch daemon is not running for {workspace_root}.")
    return 0


def _handle_watch_status(args: Namespace) -> int:
    workspace_root = require_workspace_path(args.workspace)
    payload = watch_status_payload(workspace_root)
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(_format_watch_status(payload), end="")
    return 0


def _handle_watch_restart(args: Namespace) -> int:
    workspace_root = require_workspace_path(args.workspace)
    request_watch_stop(workspace_root)
    if not wait_for_watch_to_stop(workspace_root):
        print(
            f"Synapse watch daemon did not stop within timeout for {workspace_root}.",
            file=sys.stderr,
        )
        return 2
    status = ensure_watch_daemon(
        workspace_root, poll_interval_s=args.poll_interval, automatic=False
    )
    print(f"Synapse watch daemon restarted for {workspace_root} (pid {status.pid}).")
    return 0


def _handle_mcp_install(args: Namespace) -> int:
    get_adapter(args.client)
    workspace_root = normalize_workspace_path(args.workspace)
    content = standalone_mcp_config(args.client, workspace_root)
    if args.print_config:
        print(content, end="")
        return 0
    if args.output is not None:
        output_path = Path(args.output).expanduser().resolve()
        if output_path.exists() and not args.force:
            msg = f"{output_path} already exists; use --force to replace it."
            raise FileExistsError(msg)
        if args.dry_run:
            print(f"Would write MCP config template to {output_path}")
            print()
            print(content, end="")
            return 0
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(content, encoding="utf-8")
        print(f"Wrote MCP config template to {output_path}")
        return 0
    result = install_mcp_server(
        args.client,
        workspace_root,
        scope=args.scope,
        force=args.force,
        dry_run=args.dry_run,
    )
    print(f"MCP config {result.action}: {result.path}")
    if args.dry_run:
        print()
        print(result.content_preview, end="")
    return 0


def _handle_hook(args: Namespace) -> int:
    return run_hook(args.codec, sys.stdin, sys.stdout)


def _handle_uninstall(args: Namespace) -> int:
    adapter = get_adapter(args.agent)
    workspace_root = _detect_workspace_root(normalize_workspace_path(args.path))
    if args.global_scope:
        printed = False
        if not args.keep_config and adapter.mcp.user is not None:
            config_result = uninstall_global_mcp_server(
                args.agent,
                workspace_root,
                dry_run=args.dry_run,
            )
            print(f"Global MCP config {config_result.action}: {config_result.path}")
            printed = True
        if not args.keep_instructions and adapter.global_instructions is not None:
            instructions_result = remove_global_instruction(
                args.agent,
                dry_run=args.dry_run,
            )
            print(f"Global instructions {instructions_result.status}: {instructions_result.path}")
            printed = True
        if not args.keep_skill and adapter.global_skill is not None:
            sharers = agents_sharing_skill(args.agent, workspace_root, "user")
            if sharers:
                names = ", ".join(sharer.display_name for sharer in sharers)
                path = resolve_global_skill_path(args.agent)
                print(f"Global skill kept (still used by {names}): {path}")
            else:
                skill_result = remove_global_skill(args.agent, dry_run=args.dry_run)
                print(f"Global skill {skill_result.status}: {skill_result.path}")
            printed = True
        if adapter.hook is not None and not args.keep_hook:
            hook_result = remove_hook(args.agent, dry_run=args.dry_run)
            print(f"{adapter.display_name} hook {hook_result.status}: {hook_result.path}")
            printed = True
        if not printed:
            print("Nothing selected for uninstall.")
        return 0

    printed = False
    if not args.keep_config:
        config_result = uninstall_mcp_server(
            args.agent,
            workspace_root,
            scope=args.scope,
            dry_run=args.dry_run,
        )
        print(f"MCP config {config_result.action}: {config_result.path}")
        printed = True
        if args.dry_run and config_result.content_preview:
            print()
            print(config_result.content_preview, end="")
    if not args.keep_instructions and adapter.project_instructions is not None:
        instructions_result = remove_instruction_snippet(
            args.agent,
            workspace_root,
            output_path=args.instructions_output,
            dry_run=args.dry_run,
        )
        print(f"Instructions {instructions_result.status}: {instructions_result.path}")
        printed = True
    if not args.keep_skill and adapter.project_skill is not None:
        sharers = agents_sharing_skill(args.agent, workspace_root, "project")
        if sharers:
            names = ", ".join(sharer.display_name for sharer in sharers)
            path = resolve_project_skill_path(args.agent, workspace_root)
            print(f"Skill kept (still used by {names}): {path}")
        else:
            project_skill_result = remove_project_skill(
                args.agent,
                workspace_root,
                dry_run=args.dry_run,
            )
            print(f"Skill {project_skill_result.status}: {project_skill_result.path}")
        printed = True
    if not printed:
        print("Nothing selected for uninstall.")
    return 0


def _handle_doctor(args: Namespace) -> int:
    report = run_doctor(args.path, agent=args.agent, scope=args.scope)
    if args.json:
        print(report_to_json(report), end="")
    else:
        print(format_report(report), end="")
    return 1 if has_failures(report) else 0


def _lua_options(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--lua-ls",
        type=Path,
        metavar="PATH",
        help="External LuaLS executable for saved Lua definitions in a trusted POSIX workspace.",
    )
    parser.add_argument(
        "--lua-source",
        action="append",
        metavar="FILE",
        help="Approve a workspace-relative Lua file. Repeat for up to eight files.",
    )


def build_parser() -> ArgumentParser:
    """Build the Synapse CLI parser."""
    parser = ArgumentParser(prog="synapse")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    add_cache_parser(subparsers.add_parser("cache", help="List or prune workspace indexes"))
    update_parser = subparsers.add_parser("update", help="Check PyPI for Synapse updates")
    options = update_parser.add_mutually_exclusive_group()
    options.add_argument("--check", action="store_true", help="Report only, without prompting")
    options.add_argument("--enable", action="store_true", help="Enable daily interactive checks")
    options.add_argument(
        "--background",
        action="store_true",
        help="Check daily on MCP launch and notify the agent on a later connection",
    )
    options.add_argument("--skip", metavar="VERSION", help="Skip automatic offers for this version")
    options.add_argument("--disable", action="store_true", help="Disable automatic checks")
    update_parser.set_defaults(func=updates.run_update)

    add_navigation_parsers(subparsers)

    index_parser = subparsers.add_parser("index", help="Index a workspace")
    index_parser.add_argument("path", nargs="?", default=".")
    index_parser.add_argument("--force", action="store_true", help="Reparse unchanged files")
    index_parser.set_defaults(func=_handle_index)

    install_parser = subparsers.add_parser(
        "install",
        help="Install Synapse globally for an agent",
    )
    install_parser.add_argument("agent", choices=adapter_choices())
    install_parser.add_argument("--dry-run", action="store_true")
    install_parser.add_argument("--offline", action="store_true")
    install_parser.add_argument("--no-skill", action="store_true")
    install_parser.add_argument("--no-hook", action="store_true")
    install_parser.add_argument("--force", action="store_true")
    install_parser.set_defaults(func=_handle_install)

    init_parser = subparsers.add_parser("init", help="Initialize the current workspace")
    init_parser.add_argument("--path", default=".")
    init_parser.add_argument("--dry-run", action="store_true")
    init_parser.add_argument("--offline", action="store_true")
    init_parser.add_argument("--force", action="store_true")
    init_parser.add_argument("--json", action="store_true")
    init_parser.set_defaults(func=_handle_init)

    status_parser = subparsers.add_parser("status", help="Show workspace readiness")
    status_parser.add_argument("--path", default=".")
    status_parser.add_argument("--json", action="store_true")
    status_parser.set_defaults(func=_handle_status)

    setup_parser = subparsers.add_parser("setup", help="Initialize Synapse for a workspace")
    setup_parser.add_argument(
        "agent",
        choices=adapter_choices(),
    )
    setup_parser.add_argument("--path", default=".")
    setup_parser.add_argument("--scope", choices=("project", "user"))
    setup_parser.add_argument("--dry-run", action="store_true")
    setup_parser.add_argument("--offline", action="store_true")
    instructions_group = setup_parser.add_mutually_exclusive_group()
    instructions_group.add_argument("--no-instructions", action="store_true")
    instructions_group.add_argument(
        "--write-instructions",
        action="store_true",
        help="Deprecated; instructions are installed by default",
    )
    setup_parser.add_argument("--instructions-output")
    setup_parser.add_argument("--no-skill", action="store_true")
    setup_parser.add_argument("--force", action="store_true")
    setup_parser.set_defaults(func=_handle_setup)

    backend = subparsers.add_parser("backend", help="Manage local semantic helpers")
    backend_commands = backend.add_subparsers(required=True)
    backend_list = backend_commands.add_parser(
        "list", help="Show local prerequisites, activation and queries without running tools"
    )
    backend_list.add_argument("language", nargs="?", choices=sorted(LANGUAGES), metavar="LANGUAGE")
    backend_list.add_argument(
        "--workspace",
        type=Path,
        metavar="DIR",
        help="Check root manifests and trust without starting a server",
    )
    backend_list.add_argument(
        "--project", metavar="PATH", help="Select a workspace-relative .csproj for C# MCP config"
    )
    backend_list.add_argument(
        "--mcp-config",
        choices=adapter_choices(),
        metavar="AGENT",
        help="Print MCP config for selected projects or Lua files without granting trust",
    )
    _lua_options(backend_list)
    backend_list.set_defaults(func=list_backends)
    select = backend_commands.add_parser(
        "select",
        help="Save explicit Java or Kotlin sources for CLI and plugin definitions",
        description="Select one JVM source set on a trusted POSIX workspace. "
        "Replace the previous selection with relative files or one directory. "
        "Kotlin supports up to eight files. Restart servers after changing the selection.",
    )
    select.add_argument("family", choices=("java", "kotlin", "status", "clear"))
    select.add_argument("sources", nargs="*", metavar="SOURCE")
    select.add_argument("--workspace", type=Path, default=Path("."))
    select.set_defaults(func=_select_jvm)
    start = backend_commands.add_parser(
        "start",
        allow_abbrev=False,
        help="Preview a Go, C# or TypeScript session with an installed client",
    )
    start.add_argument("agent", choices=CLIENT_COMMANDS)
    start.add_argument("--workspace", type=Path, default=Path("."), metavar="DIR")
    start.add_argument("--project", metavar="PATH", help="Select one workspace-relative .csproj")
    start.add_argument(
        "--trust", action="store_true", help="Allow project tools and launch the client now"
    )
    start.set_defaults(func=start_backend)
    install_backend = backend_commands.add_parser(
        "install",
        allow_abbrev=False,
        help="Install a helper or preview workspace requirements",
        usage="%(prog)s --detect [--workspace DIR]\n       %(prog)s PROVIDER [OPTIONS]",
    )
    install_backend.add_argument(
        "--detect", action="store_true", help="Preview required backends without installing"
    )
    install_backend.add_argument(
        "--workspace",
        dest="detect_workspace",
        type=Path,
        metavar="DIR",
        help="Directory to scan with --detect (default: current directory)",
    )
    install_backend.set_defaults(
        backend_install_parser=install_backend, func=preview_backend_install
    )
    providers = install_backend.add_subparsers(dest="backend_provider")
    release_help = (
        "Download the macOS arm64, Linux x86_64 or Windows x64 release over HTTPS and verify "
        "its pinned size and SHA-256 before running --info. Supply local files for offline setup."
    )
    csharp = providers.add_parser(
        "csharp",
        help="Install release or local Roslyn",
        description=release_help + " The release requires a .NET 11 SDK and runtime.",
    )
    csharp.add_argument(
        "--package",
        type=Path,
        help="Absolute trusted Release directory. Runs RoslynProject.dll --info.",
    )
    csharp.set_defaults(func=install_package, family="csharp")
    node_release_help = (
        "Requires Node.js on PATH. Download only the pinned npm archive over HTTPS "
        "and verify its size and SHA-256. Use --package for offline setup."
    )
    python = providers.add_parser(
        "python",
        help="Install pinned or local Pyright",
        description=node_release_help,
    )
    python.add_argument(
        "--package",
        type=Path,
        help="Absolute trusted Pyright package directory. Runs node index.js --version.",
    )
    python.set_defaults(func=install_package, family="python")
    rust = providers.add_parser(
        "rust", help="Install a trusted local rust-analyzer and SCIP bundle"
    )
    rust.add_argument(
        "--package",
        required=True,
        type=Path,
        help="Absolute directory containing bin and scip. Runs analyzer and decoder checks.",
    )
    rust.set_defaults(func=install_package, family="rust")
    go = providers.add_parser(
        "go",
        help="Install release or local Go helper",
        description=release_help + " The release requires Go 1.26.2.",
    )
    go.add_argument(
        "--helper", type=Path, help="Absolute trusted executable path. Requires --sha256."
    )
    go.add_argument("--sha256", help="Expected SHA-256 from a trusted source")
    go.set_defaults(func=install_go)
    providers.add_parser("java", help="Build with trusted JAVA_HOME").set_defaults(
        func=install_java
    )
    providers.add_parser(
        "kotlin", help="Build with trusted JAVA_HOME and KOTLIN_HOME on POSIX"
    ).set_defaults(func=install_kotlin)
    typescript = providers.add_parser(
        "typescript",
        help="Install pinned or local TypeScript",
        description=node_release_help,
    )
    typescript.add_argument(
        "--package", type=Path, help="Absolute trusted package directory. Runs its compiler."
    )
    typescript.add_argument(
        "--workspace",
        type=Path,
        metavar="DIR",
        help="Select a root tsconfig.json or jsconfig.json for --mcp-config",
    )
    typescript.add_argument(
        "--mcp-config",
        choices=adapter_choices(),
        metavar="AGENT",
        help="With --workspace, print client config instead of the installed helper path",
    )
    typescript.set_defaults(func=install_typescript)

    grammars_parser = subparsers.add_parser("grammars", help="Manage tree-sitter grammars")
    grammars_subparsers = grammars_parser.add_subparsers(dest="grammars_command", required=True)
    grammars_install = grammars_subparsers.add_parser(
        "install", help="Download all supported grammars"
    )
    grammars_install.set_defaults(func=_handle_grammars_install)

    uninstall_parser = subparsers.add_parser("uninstall", help="Remove Synapse agent setup")
    uninstall_parser.add_argument("agent", choices=adapter_choices())
    uninstall_parser.add_argument("--path", default=".")
    uninstall_parser.add_argument("--scope", choices=("project", "user"))
    uninstall_parser.add_argument("--instructions-output")
    uninstall_parser.add_argument("--keep-instructions", action="store_true")
    uninstall_parser.add_argument("--keep-config", action="store_true")
    uninstall_parser.add_argument("--keep-skill", action="store_true")
    uninstall_parser.add_argument("--keep-hook", action="store_true")
    uninstall_parser.add_argument("--global", dest="global_scope", action="store_true")
    uninstall_parser.add_argument("--dry-run", action="store_true")
    uninstall_parser.set_defaults(func=_handle_uninstall)

    hook_parser = subparsers.add_parser("hook", help="Internal agent hook entry points")
    hook_subparsers = hook_parser.add_subparsers(dest="hook_command", required=True)
    for codec in codec_choices():
        codec_parser = hook_subparsers.add_parser(
            codec,
            help="Pre-shell hook: suggest Synapse tools for shell exploration",
        )
        codec_parser.set_defaults(func=_handle_hook, codec=codec)

    trust = subparsers.add_parser(
        "trust",
        allow_abbrev=False,
        help="Allow project tools for one exact workspace, check status or revoke",
        description="synapse trust DIR allows project code to run. Use only for trusted projects. "
        "Check with synapse trust status DIR or remove with synapse trust revoke DIR. "
        "Restart servers after changes. Session approvals remain separate.",
    )
    actions = trust.add_mutually_exclusive_group()
    actions.add_argument("--status", dest="action", action="store_const", const="status")
    actions.add_argument("--revoke", dest="action", action="store_const", const="revoke")
    trust.add_argument("path", nargs="?", metavar="DIR|status|revoke")
    trust.add_argument("directory", nargs="?", metavar="DIR")
    trust.set_defaults(func=_handle_trust)

    serve_parser = subparsers.add_parser("serve", help="Internal MCP stdio entry point")
    serve_parser.add_argument("--workspace")
    serve_parser.add_argument(
        "--profile",
        choices=tuple(profile.value for profile in ToolProfile),
        default=ToolProfile.DEFAULT.value,
        help="Tool surface: 'default' (minimal coding-agent set) or 'full' (all tools)",
    )
    serve_parser.add_argument(
        "--approve-manifest",
        action="append",
        metavar="NAME",
        help="Repeat with --workspace for each trusted project manifest, once per family. "
        "Alternatively select one or two sibling Go modules with DIR/go.mod. "
        "Requires an exact workspace grant.",
    )
    serve_parser.add_argument(
        "--swift-sourcekit-lsp",
        type=Path,
        metavar="PATH",
        nargs="?",
        default=SUPPRESS,
        help="Enable saved Swift definitions. Omit PATH to search absolute PATH entries "
        "outside the package. Requires --workspace "
        "and an exact workspace grant.",
    )
    serve_parser.add_argument(
        "--dart",
        type=Path,
        metavar="PATH",
        help="Dart SDK executable for saved definitions in a trusted POSIX workspace.",
    )
    serve_parser.add_argument(
        "--dart-source",
        action="append",
        metavar="FILE",
        help="Approve one root-level Dart file. Repeat for up to eight files.",
    )
    _lua_options(serve_parser)
    serve_parser.add_argument(
        "--clangd",
        type=Path,
        metavar="PATH",
        help="External clangd for saved C or C++ definitions in a trusted POSIX workspace.",
    )
    serve_parser.add_argument(
        "--clang-source",
        action="append",
        metavar="FILE",
        help="Approve one .c or .cpp file and repeat for up to seven sibling .h or .hpp files.",
    )
    serve_parser.add_argument(
        "--phpantom",
        type=Path,
        metavar="PATH",
        help="External PHPantom executable for saved definitions in a trusted POSIX workspace.",
    )
    serve_parser.add_argument(
        "--php-source",
        action="append",
        metavar="FILE",
        help="Approve one project-relative PSR-4 class file. Repeat for up to eight files.",
    )
    serve_parser.add_argument(
        "--php-source-dir",
        action="append",
        metavar="DIR",
        help="Approve 1-8 direct .php files in one project-relative PSR-4 directory.",
    )
    java = serve_parser.add_argument_group(
        "Explicit Java project",
        "Requires --workspace and an exact workspace grant.",
    )
    java.add_argument(
        "--java-executable",
        type=Path,
        help="External JDK java executable (default: JAVA_HOME/bin/java)",
    )
    java.add_argument(
        "--java-helper",
        type=Path,
        help="External SynapseJavac.class (default: synapse backend install java output)",
    )
    java.add_argument(
        "--java-source",
        action="append",
        metavar="FILE",
        help="Repeat for each approved workspace-relative .java file",
    )
    java.add_argument(
        "--java-source-dir",
        action="append",
        metavar="DIR",
        help="Select .java files recursively in one workspace-relative subdirectory at startup",
    )
    kotlin = serve_parser.add_argument_group(
        "Explicit Kotlin project",
        "Requires a trusted --workspace, JAVA_HOME, KOTLIN_HOME and SHA-256 pins from the host.",
    )
    kotlin.add_argument(
        "--kotlin-source",
        action="append",
        metavar="FILE",
        help="Repeat for up to eight workspace-relative .kt files for Kotlin definition lookup",
    )
    kotlin.add_argument("--kotlin-caller", metavar="FILE", help="Workspace-relative .kt file")
    kotlin.add_argument(
        "--kotlin-target",
        nargs=2,
        metavar=("FILE", "SHA256"),
        help="Workspace-relative Java source",
    )
    kotlin.add_argument(
        "--kotlin-jar", nargs=2, metavar=("PATH", "SHA256"), help="External class-only target JAR"
    )
    kotlin.add_argument(
        "--kotlin-plugin",
        nargs=2,
        metavar=("PATH", "SHA256"),
        help="External compiler plugin built by synapse backend install kotlin",
    )
    serve_parser.set_defaults(func=_handle_serve)

    watch_parser = subparsers.add_parser("watch", help="Run or inspect the watch daemon")
    watch_subparsers = watch_parser.add_subparsers(dest="watch_command", required=True)
    watch_start = watch_subparsers.add_parser("start", help="Start a workspace watch daemon")
    watch_start.add_argument("--workspace", default=".")
    watch_start.add_argument("--foreground", action="store_true")
    watch_start.add_argument("--poll-interval", type=int)
    watch_start.add_argument("--once", action="store_true", help="Run one polling sweep and exit")
    watch_start.set_defaults(func=_handle_watch_start)

    watch_stop = watch_subparsers.add_parser("stop", help="Stop a workspace watch daemon")
    watch_stop.add_argument("--workspace", default=".")
    watch_stop.set_defaults(func=_handle_watch_stop)

    watch_status = watch_subparsers.add_parser("status", help="Show watch daemon status")
    watch_status.add_argument("--workspace", default=".")
    watch_status.add_argument("--json", action="store_true")
    watch_status.set_defaults(func=_handle_watch_status)

    watch_restart = watch_subparsers.add_parser("restart", help="Restart a workspace watch daemon")
    watch_restart.add_argument("--workspace", default=".")
    watch_restart.add_argument("--poll-interval", type=int)
    watch_restart.set_defaults(func=_handle_watch_restart)

    mcp_parser = subparsers.add_parser("mcp", help="MCP client helpers")
    mcp_subparsers = mcp_parser.add_subparsers(dest="mcp_command", required=True)
    install_parser = mcp_subparsers.add_parser("install", help="Print or write an MCP config")
    install_parser.add_argument("client", choices=adapter_choices())
    install_parser.add_argument("--workspace", default=".")
    install_parser.add_argument("--scope", choices=("project", "user"))
    install_parser.add_argument("--output")
    install_parser.add_argument("--dry-run", action="store_true")
    install_parser.add_argument("--print", dest="print_config", action="store_true")
    install_parser.add_argument("--force", action="store_true")
    install_parser.set_defaults(func=_handle_mcp_install)

    doctor_parser = subparsers.add_parser("doctor", help="Validate Synapse through MCP")
    doctor_parser.add_argument("--path", default=".")
    doctor_parser.add_argument("--agent", choices=adapter_choices())
    doctor_parser.add_argument(
        "--scope",
        choices=("project", "user"),
        help="Check MCP config and instructions at this scope for --agent.",
    )
    doctor_parser.add_argument("--json", action="store_true")
    doctor_parser.set_defaults(func=_handle_doctor)

    build_ignore_parser(subparsers)

    config_parser = subparsers.add_parser("config", help="Manage Synapse configuration")
    config_subparsers = config_parser.add_subparsers(dest="config_command")
    build_config_parser(config_subparsers)

    return parser


def _print_help_header() -> None:
    """Keep the Pixel header out of pipes and terminals without color or UTF-8."""
    if (
        not sys.stdout.isatty()
        or "NO_COLOR" in os.environ
        or os.environ.get("TERM") == "dumb"
        or (sys.stdout.encoding or "").lower() != "utf-8"
        or shutil.get_terminal_size().columns < 80
        or (os.name == "nt" and not os.environ.get("WT_SESSION"))
    ):
        return
    print(
        "\033[94m ▄█▀▀▀█▄ ▀\033[0m  Synapse  /  LRT\n"
        "\033[94m██     ██ \033[0m  Local code context for AI agents\n"
        "\033[94m ▀█▄▄▄██  \033[0m\n"
        "\033[94m       ▀█▄\033[0m  Try: synapse install codex\n"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Synapse CLI."""
    arguments = list(argv) if argv is not None else sys.argv[1:]
    if not arguments or arguments in (["-h"], ["--help"]):
        _print_help_header()
    if not arguments:
        parser = build_parser()
        parser.print_help()
        print()
        print("Get started: synapse install <agent>")
        return 0
    parser = build_parser()
    namespace = parser.parse_args(arguments)
    if (install_parser := getattr(namespace, "backend_install_parser", None)) is not None:
        if namespace.backend_provider is None:
            if not namespace.detect:
                install_parser.error("choose a backend provider or use --detect")
        elif namespace.detect or namespace.detect_workspace is not None:
            install_parser.error("use --detect [--workspace DIR] without a backend provider")
        elif namespace.backend_provider == "go":
            if (namespace.helper is None) != (namespace.sha256 is None):
                install_parser.error("provide --helper and --sha256 together")
            if namespace.helper is None:
                namespace.func = install_release
        elif namespace.backend_provider == "csharp" and namespace.package is None:
            namespace.func = install_release
    func = getattr(namespace, "func", None)
    if func is None:
        parser.print_help()
        return 1
    try:
        result = int(func(namespace))
        if result == 0 and namespace.command in {"install", "setup", "status", "doctor"}:
            updates.maybe_offer_update(namespace)
            if namespace.command in {"install", "setup"}:
                maybe_offer_cleanup(namespace)
        return result
    except (
        FileExistsError,
        GrammarNotInstalledError,
        LanguagePackError,
        ValueError,
        WatchDaemonError,
        WorkspaceNotReadyError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
