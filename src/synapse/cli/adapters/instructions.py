"""Install and remove known Synapse renderings without rewriting adjacent user text."""

import hashlib
import re
from importlib import resources
from pathlib import Path

from synapse.cli.adapters.model import (
    AgentAdapter,
    InstructionInstallResult,
    InstructionMode,
    InstructionTarget,
)
from synapse.cli.adapters.paths import resolve_project_path, resolve_user_path
from synapse.cli.adapters.registry import ADAPTERS, get_adapter
from synapse.core.workspace import normalize_workspace_path

ADAPTERS_ROOT = resources.files("synapse") / "adapters"
PROJECT_INSTRUCTION_SNIPPET = ADAPTERS_ROOT / "project-instructions-snippet.md"
GLOBAL_INSTRUCTION_SNIPPET = ADAPTERS_ROOT / "global-instructions-snippet.md"

MANAGED_HEADINGS: tuple[str, ...] = (
    "## Synapse Context Engine (use first)",
    "## Synapse code context",
)
LEGACY_BEGIN_MARKER = "<!-- BEGIN SYNAPSE CONTEXT ENGINE -->"
LEGACY_END_MARKER = "<!-- END SYNAPSE CONTEXT ENGINE -->"
# SHA-256 of stripped release templates, before rendering the adapter id.
_GLOBAL_050_SHA256 = "11946b5aa06001b5c15483fe74e920bc3141bf0939a44ade2d49ded08044173c"
_PROJECT_050_SHA256 = "df0124144ee94960e4a148a8932514142df66322ddc55b3d734a6641b536ebd9"
_PROJECT_070_SHA256 = "f70ab2b301b9c37e85501ce7a6a6941deeca2d0a190bd3cc001b5de7fd9384a8"
_ANCHORS = re.compile(
    r"^(?:"
    + "|".join(map(re.escape, (*MANAGED_HEADINGS, LEGACY_BEGIN_MARKER, LEGACY_END_MARKER)))
    + r")\r?$",
    re.MULTILINE,
)


def find_managed_instruction_span(existing: str) -> tuple[int, int] | None:
    """Locate a single candidate section. Its contents still need verification."""
    anchors = list(_ANCHORS.finditer(existing))
    if LEGACY_BEGIN_MARKER in existing or LEGACY_END_MARKER in existing:
        if (
            len(anchors) in (2, 3)
            and anchors[0].group().rstrip() == LEGACY_BEGIN_MARKER
            and anchors[-1].group().rstrip() == LEGACY_END_MARKER
            and existing.count(LEGACY_BEGIN_MARKER) == existing.count(LEGACY_END_MARKER) == 1
        ):
            return anchors[0].start(), anchors[-1].start() + len(LEGACY_END_MARKER)
        raise ValueError("Ambiguous legacy Synapse markers.")
    if not anchors:
        return None
    if len(anchors) != 1:
        raise ValueError("Multiple Synapse instruction headings.")
    start = anchors[0].start()
    end = existing.find("\n#", start)
    section = existing[start:] if end < 0 else existing[start:end]
    return start, start + len(section.rstrip("\r\n"))


def has_managed_instruction_block(existing: str) -> bool:
    """Return whether the text contains a Synapse-managed instruction block."""
    try:
        span = find_managed_instruction_span(existing)
        if span is None:
            return False
        start, end = span
        return _rendering_status(existing[start:end].replace("\r\n", "\n")) != "modified"
    except ValueError:
        return False


def project_snippet(agent_id: str) -> str:
    """Render the shared project instruction snippet for one adapter."""
    template = PROJECT_INSTRUCTION_SNIPPET.read_text(encoding="utf-8")
    return template.format(agent_id=agent_id)


def global_snippet() -> str:
    """Return the agent-independent global bootstrap snippet."""
    return GLOBAL_INSTRUCTION_SNIPPET.read_text(encoding="utf-8")


def _owned_document(block: str, target: InstructionTarget) -> str:
    if not target.frontmatter:
        return f"{block}\n"
    lines = [f"{key}: {value}" for key, value in target.frontmatter]
    return "---\n" + "\n".join(lines) + "\n---\n\n" + block + "\n"


def _target_path(
    workspace_root: Path,
    relative_path: str,
    output_path: str | Path | None,
) -> Path:
    if output_path is None:
        return workspace_root / relative_path
    candidate = Path(output_path).expanduser()
    if candidate.is_absolute():
        return candidate
    return workspace_root / candidate


def resolve_instruction_path(
    agent_id: str,
    workspace_path: str | Path,
    *,
    output_path: str | Path | None = None,
) -> Path:
    """Resolve the repository instruction target for an adapter."""
    adapter = get_adapter(agent_id)
    workspace_root = normalize_workspace_path(workspace_path)
    target = adapter.project_instructions
    if target is None:
        msg = f"{adapter.display_name} does not support project instructions."
        raise ValueError(msg)
    return _target_path(workspace_root, target.location.path, output_path)


def resolve_global_instruction_path(agent_id: str) -> Path:
    """Return the global instruction file for an adapter."""
    adapter = get_adapter(agent_id)
    target = adapter.global_instructions
    if target is None:
        msg = f"{adapter.display_name} does not support global instructions."
        raise ValueError(msg)
    return resolve_user_path(target.location)


def _rendering_status(block: str) -> str:
    if block.startswith(LEGACY_BEGIN_MARKER):
        block = block.removeprefix(LEGACY_BEGIN_MARKER + "\n").removesuffix(
            "\n" + LEGACY_END_MARKER
        )
        if hashlib.sha256(block.encode()).hexdigest() == _GLOBAL_050_SHA256:
            return "stale"
    if block == global_snippet().strip():
        return "current"
    # Several agents share AGENTS.md. Only the doctor command varies.
    before, separator, tail = block.rpartition("--agent ")
    agent = tail.removesuffix("`.")
    if separator and agent in ADAPTERS and tail.endswith("`."):
        if block == project_snippet(agent).strip():
            return "current"
        template = before + separator + "{agent_id}`."
        if hashlib.sha256(template.encode()).hexdigest() in {
            _PROJECT_070_SHA256,
            _PROJECT_050_SHA256,
        }:
            return "stale"
    return "modified"


def _instruction_state(
    path: Path, target: InstructionTarget
) -> tuple[str, str, tuple[int, int] | None]:
    if path.is_symlink():
        return "ambiguous", "", None
    if not path.exists():
        return "absent", "", None
    if not path.is_file() or path.stat().st_nlink > 1:
        return "ambiguous", "", None
    try:
        existing = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return "ambiguous", "", None
    try:
        span = find_managed_instruction_span(existing)
    except ValueError:
        return "ambiguous", existing, None
    if span is None:
        return "unmanaged", existing, None
    start, end = span
    block = existing[start:end].replace("\r\n", "\n")
    if target.mode is InstructionMode.OWNED:
        document = _owned_document(block, target)
        if existing.replace("\r\n", "\n") != document:
            return "modified", existing, span
    status = _rendering_status(block)
    if status == "current":
        global_target = target.location.path.startswith("~/")
        if block.startswith(LEGACY_BEGIN_MARKER) or global_target != block.startswith(
            MANAGED_HEADINGS[1]
        ):
            status = "stale"
    return status, existing, span


def instruction_status(path: Path, target: InstructionTarget) -> str:
    """Check freshness without changing the instruction file."""
    return _instruction_state(path, target)[0]


def install_instructions(
    path: Path,
    snippet: str,
    target: InstructionTarget,
    *,
    force: bool = False,
    dry_run: bool = False,
) -> InstructionInstallResult:
    """Install a verified block or a dedicated instruction file."""
    status, existing, span = _instruction_state(path, target)
    owned = target.mode is InstructionMode.OWNED
    if status == "ambiguous" or (status == "modified" and not owned):
        raise FileExistsError(f"{path} has {status} Synapse instructions. Review manually.")
    if owned and status in {"unmanaged", "modified"} and not force:
        raise FileExistsError(f"{path} has {status} instructions. Review before using --force.")

    block = snippet.strip()
    newline = "\r\n" if "\r\n" in existing else "\n"
    if owned:
        updated = _owned_document(block, target).replace("\n", newline)
    elif span is None:
        separator = "" if not existing or existing.endswith(newline * 2) else newline
        if existing and not existing.endswith("\n"):
            separator += newline
        updated = existing + separator + block.replace("\n", newline) + newline
    else:
        start, end = span
        updated = existing[:start] + block.replace("\n", newline) + existing[end:]
    if updated == existing:
        return InstructionInstallResult(path, "unchanged")
    creating = status == "absent"
    if dry_run:
        return InstructionInstallResult(path, "would-create" if creating else "would-update")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(updated.encode())
    return InstructionInstallResult(path, "created" if creating else "updated")


def remove_instructions(
    path: Path,
    target: InstructionTarget,
    *,
    dry_run: bool = False,
) -> InstructionInstallResult:
    """Preserve unknown and locally edited instructions on uninstall."""
    status, existing, span = _instruction_state(path, target)
    if span is None or status == "modified":
        return InstructionInstallResult(path, status)
    if dry_run:
        return InstructionInstallResult(path, "would-remove")
    start, end = span
    if target.mode is InstructionMode.OWNED:
        path.unlink()
        _prune_empty_parents(path)
    else:
        suffix = re.sub(r"^(?:\r?\n){1,2}", "", existing[end:])
        prefix = existing[:start]
        if not suffix:
            prefix = re.sub(r"(\r?\n)\1\Z", r"\1", prefix)
        remaining = prefix + suffix
        if remaining:
            path.write_bytes(remaining.encode())
        else:
            path.unlink()
    return InstructionInstallResult(path, "removed")


def _prune_empty_parents(path: Path) -> None:
    parent = path.parent
    if parent.exists() and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()


def install_instruction_snippet(
    agent_id: str,
    workspace_path: str | Path,
    *,
    output_path: str | Path | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> InstructionInstallResult:
    """Install an adapter instruction snippet into a repository file."""
    target = _require_project_target(get_adapter(agent_id))
    path = resolve_instruction_path(agent_id, workspace_path, output_path=output_path)
    return install_instructions(
        path,
        project_snippet(agent_id),
        target,
        force=force,
        dry_run=dry_run,
    )


def remove_instruction_snippet(
    agent_id: str,
    workspace_path: str | Path,
    *,
    output_path: str | Path | None = None,
    dry_run: bool = False,
) -> InstructionInstallResult:
    """Remove a Synapse instruction snippet from a repository file."""
    target = _require_project_target(get_adapter(agent_id))
    path = resolve_instruction_path(agent_id, workspace_path, output_path=output_path)
    return remove_instructions(path, target, dry_run=dry_run)


def install_global_instruction(
    agent_id: str,
    *,
    force: bool = False,
    dry_run: bool = False,
) -> InstructionInstallResult:
    """Install the concise Synapse bootstrap rule in global agent instructions."""
    target = _require_global_target(get_adapter(agent_id))
    path = resolve_global_instruction_path(agent_id)
    return install_instructions(path, global_snippet(), target, force=force, dry_run=dry_run)


def remove_global_instruction(
    agent_id: str,
    *,
    dry_run: bool = False,
) -> InstructionInstallResult:
    """Remove the marker-managed global Synapse bootstrap rule."""
    target = _require_global_target(get_adapter(agent_id))
    path = resolve_global_instruction_path(agent_id)
    return remove_instructions(path, target, dry_run=dry_run)


def _require_project_target(adapter: AgentAdapter) -> InstructionTarget:
    if adapter.project_instructions is None:
        msg = f"{adapter.display_name} does not support project instructions."
        raise ValueError(msg)
    return adapter.project_instructions


def _require_global_target(adapter: AgentAdapter) -> InstructionTarget:
    if adapter.global_instructions is None:
        msg = f"{adapter.display_name} does not support global instructions."
        raise ValueError(msg)
    return adapter.global_instructions


def project_instruction_path(adapter: AgentAdapter, workspace_path: str | Path) -> Path:
    """Resolve an adapter's default project instruction path."""
    target = _require_project_target(adapter)
    return resolve_project_path(target.location, workspace_path)
