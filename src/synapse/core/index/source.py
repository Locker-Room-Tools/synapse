"""Bounded on-disk source slices for indexed symbols."""

import hashlib
from dataclasses import dataclass
from io import BytesIO
from itertools import islice
from pathlib import Path

from synapse.core.models import Symbol


@dataclass(frozen=True, slots=True)
class SourceSlice:
    """A bounded run of source lines for one symbol."""

    start_line: int
    end_line: int
    text: str
    truncated: bool


@dataclass(frozen=True, slots=True)
class VerifiedWindow:
    """A window read that either matched the stored content hash or says why not.

    ``stale`` means the file was readable but its bytes no longer hash to the
    stored ``content_hash``; ``slice`` is then always None, so drifted content
    can never be served as a continuation of an older window.
    """

    slice: SourceSlice | None
    stale: bool


def hash_source(source_bytes: bytes) -> str:
    """Return the canonical content hash for loaded source bytes.

    The single definition shared by the indexing pipeline, the watch daemon, and
    verified window reads — the three must agree or every verification is noise.
    """
    return hashlib.sha256(source_bytes).hexdigest()


def read_verified_source_window(
    root: Path, symbol: Symbol, *, start_line: int, max_lines: int, content_hash: str
) -> VerifiedWindow:
    """Read a window only if the on-disk bytes still hash to ``content_hash``.

    The bytes are read once and both hashed and sliced, so the verification and
    the returned text cannot disagree. A mismatch returns ``stale`` instead of a
    slice: head and continuation windows are both served through this check, so
    post-index bytes are never presented as the stored span and two windows can
    never come from different file versions.
    """
    absolute_path = root / symbol.file_path
    try:
        source_bytes = absolute_path.read_bytes()
    except OSError:
        return VerifiedWindow(slice=None, stale=False)
    if hash_source(source_bytes) != content_hash:
        return VerifiedWindow(slice=None, stale=True)
    window = _window_from_bytes(source_bytes, symbol, start_line=start_line, max_lines=max_lines)
    return VerifiedWindow(slice=window, stale=False)


def _window_from_bytes(
    source: bytes, symbol: Symbol, *, start_line: int, max_lines: int
) -> SourceSlice | None:
    if start_line < 1 or start_line > len(source):
        return None
    # BytesIO counts LF like tree-sitter. Read one extra line to detect truncation.
    limit = max(1, max_lines)
    stop = min(start_line + limit, len(source))
    lines = list(islice(BytesIO(source), start_line - 1, stop))
    if not lines:
        return None
    body_lines = lines[: max(0, symbol.end_line - start_line + 1)]
    truncated = len(body_lines) > limit
    if truncated:
        body_lines.pop()
    text = b"".join(body_lines).decode("utf-8", errors="replace")
    return SourceSlice(
        start_line=start_line,
        end_line=start_line + len(body_lines) - 1,
        text=text.replace("\r\n", "\n").removesuffix("\n"),
        truncated=truncated,
    )
