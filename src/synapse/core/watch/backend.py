"""Periodic polling with optional native wakeups for the same reconciliation sweep."""

import threading
from collections.abc import Generator, Set
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from importlib import import_module
from pathlib import Path
from typing import Protocol

from synapse.core.config import PROJECT_CONFIG_DIR, active_ignore_matcher
from synapse.core.workspace import data_dir_path


class RawEventKind(StrEnum):
    """Backend-level filesystem event kinds."""

    CREATED = "created"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"
    OVERFLOW = "overflow"


@dataclass(frozen=True, slots=True)
class RawEvent:
    """One event emitted by a concrete filesystem watcher."""

    path: Path
    kind: RawEventKind
    timestamp: float
    old_path: Path | None = None


class WatchBackend(Protocol):
    """Interface hiding concrete OS-watch implementations."""

    name: str
    degraded: bool

    def start(self) -> None:
        """Start capturing filesystem changes."""

    def stop(self) -> None:
        """Stop capturing filesystem changes."""

    def wait(self, stop: threading.Event, timeout: float) -> bool:
        """Return true to leave the wait loop for a sweep or shutdown."""


@dataclass(slots=True)
class PollingWatchBackend:
    """Dependency-free backend descriptor for reconcile-only polling mode."""

    root: Path
    name: str = "polling"
    degraded: bool = False

    def start(self) -> None:
        """Polling mode has no native watcher to arm."""

    def stop(self) -> None:
        """Polling mode has no native watcher to stop."""

    def wait(self, stop: threading.Event, timeout: float) -> bool:
        return stop.wait(timeout)


def _needs_sweep(root: Path, changes: Set[tuple[object, str]]) -> bool:
    """Skip a hint only when every path is below a pruned directory."""
    if not changes:
        return False
    # Prefer one normal scan to inspecting a large or ambiguous notification.
    if len(changes) > 256:
        return True
    matcher = active_ignore_matcher(root)
    for _, path in changes:
        try:
            parts = Path(path).relative_to(root).parts
        except ValueError:
            return True
        if (
            len(parts) < 2
            or ".." in parts
            or ".git" in parts
            or parts[0] == PROJECT_CONFIG_DIR
            or parts[-1] == "pyvenv.cfg"
            or not matcher.ignores_relative_path(parts[:-1], is_dir=True)
        ):
            return True
    return False


class EventWatchBackend(PollingWatchBackend):
    """Native events are only hints. A lost hint cannot suppress the timer."""

    _changes: Generator[set[tuple[object, str]], None, None] | None = None

    def start(self) -> None:
        try:
            watch = import_module("watchfiles").watch
            self._changes = watch(
                self.root,
                debounce=100,
                step=25,
                rust_timeout=150,
                yield_on_timeout=True,
                watch_filter=None,
                force_polling=False,
            )
            # Arm the lazy generator before the first sweep closes the startup gap.
            next(self._changes)
            self.name = "events"
        except Exception:
            self.stop()

    def wait(self, stop: threading.Event, timeout: float) -> bool:
        if self._changes is None or timeout < 0.15:
            return stop.wait(timeout)
        if stop.is_set():
            return True
        try:
            return _needs_sweep(self.root, next(self._changes))
        except Exception:
            # Reconcile once immediately on loss of the native stream.
            self.stop()
            return True

    def stop(self) -> None:
        changes, self._changes = self._changes, None
        self.name = "polling"
        if changes is not None:
            # A native teardown failure must not block release of the workspace lock.
            with suppress(Exception):
                changes.close()


def watch_backend(root: Path, *, events: bool) -> WatchBackend:
    # Status and SQLite writes under a watched root would trigger our own sweeps.
    if events and not data_dir_path(root).resolve().is_relative_to(root):
        return EventWatchBackend(root)
    return PollingWatchBackend(root)
