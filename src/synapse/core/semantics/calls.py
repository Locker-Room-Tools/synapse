"""Immutable, build-specific call candidates for bounded path reads."""

from bisect import bisect_left
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from operator import itemgetter

from synapse.core.models import Symbol
from synapse.core.semantics.evidence import Evidence, Snapshot

type Position = tuple[str, int]
type Entries = tuple[tuple[Position, Evidence], ...]


@dataclass(frozen=True, slots=True)
class CallBatch:
    snapshot: Snapshot
    outgoing: Entries
    incoming: Entries
    excluded: tuple[tuple[str, int], ...]
    selected_files: frozenset[str] | None = None

    @classmethod
    def collect(
        cls,
        snapshot: Snapshot,
        batch: Mapping[Position, tuple[Evidence, ...]],
        selected_files: frozenset[str] | None = None,
    ) -> "CallBatch":
        outgoing = []
        incoming = []
        excluded: Counter[str] = Counter()
        for key, facts in batch.items():
            if any(f.snapshot != snapshot or (f.site.file, f.site.start) != key for f in facts):
                raise ValueError("Mismatched semantic batch")
            if len(facts) != 1:
                excluded["ambiguous" if facts else "unavailable"] += 1
                continue
            (fact,) = facts
            if fact.role != "call" or not fact.owner or len(fact.targets) != 1:
                excluded[fact.role if fact.role != "call" else "invalid"] += 1
                continue
            (target,) = fact.targets
            outgoing.append(((fact.owner.file, fact.owner.start), fact))
            incoming.append(((target.file, target.start), fact))
        # Bind to structural IDs only inside the reader's pinned transaction.
        outgoing.sort(key=itemgetter(0))
        incoming.sort(key=itemgetter(0))
        return cls(
            snapshot,
            tuple(outgoing),
            tuple(incoming),
            tuple(sorted(excluded.items())),
            selected_files,
        )

    def candidates(self, node: Symbol, reverse: bool, limit: int) -> tuple[Evidence, ...] | None:
        entries = self.incoming if reverse else self.outgoing
        begin = bisect_left(entries, (node.file_path, node.start_byte), key=itemgetter(0))
        end = bisect_left(entries, (node.file_path, node.end_byte), key=itemgetter(0))
        if end - begin > limit:
            return None
        return tuple(f for _, f in entries[begin:end])
