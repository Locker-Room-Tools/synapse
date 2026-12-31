"""Opt-in semantic refresh independent of the structural watcher and its writer lock."""

from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field, replace
from os.path import samestat
from pathlib import Path
from threading import Event, Lock, Thread
from types import MappingProxyType
from typing import Literal
from uuid import uuid4

from synapse.core.semantics import CallBatch, Evidence, Snapshot, UnsupportedInputs
from synapse.core.trust import is_trusted
from synapse.core.watch.backend import watch_backend

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]
type Artifacts = dict[str, tuple[tuple[str, bytes], ...]]


@dataclass(frozen=True, slots=True)
class IncrementalCompiler:
    compile: Callable[[Snapshot, Mapping[str, bytes], Event, Artifacts], Batch]


type Producer = Callable[
    [Snapshot, Mapping[str, bytes], Event],
    Batch | tuple[Batch, frozenset[str] | None],
]


class InputsPending(Exception):
    """Background input discovery has not finished yet."""


class SemanticWorkspace:
    """One explicitly selected backend and project. Reads never schedule work."""

    def __init__(
        self,
        root: Path,
        *,
        provider: str,
        version: str,
        inputs: Callable[[], tuple[str, Mapping[str, bytes]]],
        produce: Producer | IncrementalCompiler,
        path_languages: tuple[str, ...] = (),
    ) -> None:
        self._root = root.resolve(strict=True)
        self._path_languages = path_languages
        self._identity = self._root.stat()
        self._provider = provider
        self._version = version
        self._inputs = inputs
        self._produce = produce
        self._lock = Lock()
        self._requested: Snapshot | None = None
        self._artifacts: Artifacts = {}
        self._published: Batch | None = None
        self._calls: CallBatch | None = None
        self._cancel = Event()
        self._pending: Future[None] | None = None
        self._running = False
        self.error: str | None = None
        self.failure_reason: Literal["pending", "unsupported-inputs", "analysis-failed"] = "pending"

    @property
    def root(self) -> Path:
        return self._root

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def path_languages(self) -> tuple[str, ...]:
        """Only explicitly scoped call providers can serve ordinary path requests."""
        return self._path_languages

    def _withdraw(self, *, keep_artifacts: bool = False) -> None:
        if not keep_artifacts:
            self._artifacts = {}
        self.failure_reason = "pending"
        self._cancel.set()
        if self._pending is not None:
            self._pending.cancel()
        self._requested = None
        self._published = None
        self._calls = None

    def invalidate(self) -> None:
        """Withdraw a generation on external dependency changes or lost events."""
        with self._lock:
            self._withdraw()

    def _check(self) -> tuple[Snapshot, Mapping[str, bytes]] | None:
        """Reconcile the complete declared inputs even when a native hint was missed."""
        try:
            if not samestat(self._identity, self._root.stat()):
                raise OSError("Workspace replaced")
            build, captured = self._inputs()
            sources = dict(captured)
            active = self._requested
            observed = Snapshot.capture(
                self._root,
                sources,
                provider=self._provider,
                version=self._version,
                build=build,
                generation=active.generation if active else uuid4().hex,
            )
        except InputsPending:
            self._withdraw()
            self.error = None
            return None
        except Exception as exc:
            self._withdraw()
            self.error = str(exc)
            self.failure_reason = "analysis-failed"
            return None
        if active is not None and observed != active:
            self._withdraw(keep_artifacts=active.build == observed.build)
            observed = replace(observed, generation=uuid4().hex)
        return observed, sources

    def pending_analysis(self) -> tuple[Snapshot, Future[None]] | None:
        """Capture an existing unpublished job and its generation together."""
        with self._lock:
            if (
                self._requested is None
                or self._published is not None
                or self._pending is None
                or self._pending.done()
            ):
                return None
            return self._requested, self._pending

    def current(self) -> Snapshot | None:
        """Validate a published generation without invoking the producer."""
        with self._lock:
            if self._published is not None:
                self._check()
            return self._requested if self._published is not None else None

    def calls(self) -> CallBatch | None:
        """Capture a generation without holding the monitor lock during traversal."""
        with self._lock:
            if self._calls is not None:
                self._check()
            return self._calls

    def peek_calls(self) -> CallBatch | None:
        """For optional hints only. Validate the same batch before returning evidence."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            return self._calls
        finally:
            self._lock.release()

    def confirm_calls(self, batch: CallBatch) -> bool:
        """Drop optional evidence if the monitor is busy or its inputs changed."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._calls is not batch:
                return False
            self._check()
            return self._calls is batch
        finally:
            self._lock.release()

    def at(self, file: str, offset: int) -> tuple[Evidence, ...]:
        with self._lock:
            if self._published is not None:
                self._check()
            return self._published.get((file, offset), ()) if self._published else ()

    def analyze_once(
        self, previous: "SemanticWorkspace | None" = None, stop: Event | None = None
    ) -> None:
        """Populate a fresh, exclusively owned host for an explicit shell lookup."""
        if self._running or self._requested is not None:
            raise RuntimeError("Expected a fresh semantic workspace")
        if not is_trusted(self.root):
            return
        checked = self._check()
        if not checked:
            return
        snapshot, sources = checked
        if previous is not None and previous._published is not None:
            prior = previous._requested
            if (
                prior is not None
                and samestat(self._identity, previous._identity)
                and replace(snapshot, generation=prior.generation, hashes=prior.hashes) == prior
            ):
                self._artifacts = previous._artifacts
                if snapshot.hashes == prior.hashes:
                    self._requested = prior
                    self._published = previous._published
                    self._calls = previous._calls
                    return
        cancel = stop or self._cancel
        if cancel.is_set() or not is_trusted(self.root):
            return
        self._requested = snapshot
        self._analyze(snapshot, sources, cancel)
        # A first MSBuild design-time load can add generated inputs under obj/.
        if self._provider != "Roslyn" or self._published is not None or cancel.is_set():
            return
        refreshed = self._check()
        if (
            refreshed
            and sources.items() < refreshed[1].items()
            and all("obj" in Path(p).parts for p in refreshed[1].keys() - sources.keys())
            and is_trusted(self.root)
        ):
            self._requested, sources = refreshed
            self._cancel = Event()
            self.error = None
            self._analyze(self._requested, sources, stop or self._cancel)

    def _analyze(self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> None:
        try:
            artifacts: Artifacts = {}
            if not isinstance(self._produce, IncrementalCompiler):
                result = self._produce(snapshot, sources, cancel)
            else:
                # Commit compiler outputs only together with the validated publication.
                with self._lock:
                    artifacts = self._artifacts.copy()
                result = self._produce.compile(snapshot, sources, cancel, artifacts)
            if cancel.is_set():
                return
            facts, selected_files = result if isinstance(result, tuple) else (result, None)
            batch = dict(facts)
            calls = CallBatch.collect(snapshot, batch, selected_files)
        except Exception as exc:
            with self._lock:
                if self._requested is snapshot:
                    self.error = str(exc)
                    self.failure_reason = (
                        "unsupported-inputs"
                        if isinstance(exc, UnsupportedInputs)
                        else "analysis-failed"
                    )
            return
        with self._lock:
            if self._requested is not snapshot:
                return
            self._check()
            if self._requested is snapshot and not cancel.is_set():
                self._artifacts = artifacts
                self._published = batch
                self._calls = calls

    def _monitor(self, stop: Event, events: bool) -> None:
        backend = watch_backend(self._root, events=events)
        try:
            backend.start()
            with ThreadPoolExecutor(max_workers=1) as pool:
                while not stop.is_set():
                    with self._lock:
                        checked = self._check()
                        if checked and self._requested is None and not stop.is_set():
                            snapshot, sources = checked
                            self._requested = snapshot
                            self.error = None
                            self.failure_reason = "pending"
                            self._cancel = Event()
                            self._pending = pool.submit(
                                self._analyze, snapshot, sources, self._cancel
                            )
                    previous = backend.name
                    backend.wait(stop, 0.2)
                    if backend.name != previous:
                        self.invalidate()
        finally:
            backend.stop()

    @contextmanager
    def watch(self, *, events: bool = True) -> Iterator[None]:
        with _watch_all((self,), events):
            yield

    @contextmanager
    def _run(self, stop: Event, events: bool) -> Iterator[None]:
        with self._lock:
            if self._running:
                raise RuntimeError("Semantic monitor already running")
            self._running = True
        try:
            thread = Thread(target=self._monitor, args=(stop, events))
            thread.start()
            try:
                yield
            finally:
                thread.join()
        finally:
            with self._lock:
                self._running = False


@contextmanager
def _watch_all(monitors: tuple[SemanticWorkspace, ...], events: bool) -> Iterator[None]:
    # Stop scheduling and cancel every producer before joining any monitor.
    stop = Event()
    with ExitStack() as running, ExitStack() as cancellation:
        try:
            for host in monitors:
                running.enter_context(host._run(stop, events))
                cancellation.callback(host.invalidate)
            yield
        finally:
            stop.set()


@dataclass(frozen=True, slots=True)
class PathOwners:
    """A missing monitor reserves its languages even when tool selection failed."""

    root: Path
    owners: Mapping[str, SemanticWorkspace | None]
    go_modules: Mapping[str, SemanticWorkspace | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for language, host in self.owners.items():
            if host is not None and (host.root != self.root or language not in host.path_languages):
                raise ValueError("Invalid path owner")
        modules = dict(self.go_modules)
        if modules and ("go" in self.owners or len(modules) > 2):
            raise ValueError("Expected at most two independent Go modules without a root Go owner")
        for directory, host in modules.items():
            if directory in {"", ".", "..", ".git"} or any(c in directory for c in "/\\:\0"):
                raise ValueError("Expected a direct child module directory")
            if host is not None and (host.root != self.root or host.path_languages != ("go",)):
                raise ValueError("Invalid Go module owner")
        if len(modules) == 2 and None not in modules.values() and len(set(modules.values())) != 2:
            raise ValueError("Go modules require separate monitors")
        object.__setattr__(self, "go_modules", MappingProxyType(modules))
        object.__setattr__(self, "owners", MappingProxyType(dict(self.owners)))

    def owner_for(self, language: str, file_path: str) -> SemanticWorkspace | None:
        if language == "go" and self.go_modules:
            parts = file_path.split("/")
            if len(parts) < 2 or {"", ".", ".."}.intersection(parts) or "\\" in file_path:
                return None
            return self.go_modules.get(parts[0])
        return self.owners.get(language)

    @property
    def path_languages(self) -> tuple[str, ...]:
        return (*self.owners, "go") if self.go_modules else tuple(self.owners)

    @contextmanager
    def watch(self, *, events: bool = True) -> Iterator[None]:
        hosts = (*self.owners.values(), *self.go_modules.values())
        monitors = tuple(dict.fromkeys(host for host in hosts if host is not None))
        with _watch_all(monitors, events):
            yield
