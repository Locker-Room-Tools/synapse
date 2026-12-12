"""Bounded session aliases for handles exposed by navigation payloads."""

import secrets
from base64 import urlsafe_b64decode
from collections import OrderedDict
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Lock
from typing import Any

from research.context.cost import map_handles
from synapse.core.index import ReadProjections, is_symbol_handle, symbol_handle

_Payload = dict[str, Any]
_Identity = tuple[str, str]


def _map_payload(payload: _Payload, replace: Callable[[object], object]) -> _Payload:
    mapped = map_handles(payload, replace)
    for key in ("matches", "weak"):
        if key in payload:
            mapped[key] = [{**entry, "h": replace(entry["h"])} for entry in payload[key]]
    if "map" in payload and "entrypoints" in payload["map"]:
        mapped["map"] = {
            **payload["map"],
            "entrypoints": [
                {**entry, "h": replace(entry["h"])} if "h" in entry else entry
                for entry in payload["map"]["entrypoints"]
            ],
        }
    return mapped


class Aliases:
    """Keep the most recently exposed identities for one workspace session."""

    def __init__(self, root: Path, capacity: int = 8192) -> None:
        if type(capacity) is not int or capacity < 1:
            raise ValueError("alias capacity must be a positive integer")
        self._root = root.resolve()
        self._capacity = capacity
        self._session = secrets.token_urlsafe(16)
        self._next = 0
        self._identities: OrderedDict[int, _Identity] = OrderedDict()
        self._aliases: dict[_Identity, int] = {}
        self._lock = Lock()

    def _check_root(self, root: Path) -> None:
        if root.resolve() != self._root:
            raise ValueError("foreign alias workspace")

    def bind(self, alias: object) -> str:
        """Attach the full session nonce to one integer using decimal text."""
        if type(alias) is not int or not 0 <= alias < 10**20:
            raise ValueError("invalid alias")
        nonce = int.from_bytes(urlsafe_b64decode(self._session + "=="))
        return f"{nonce:039d}{alias}"

    def unbind(self, selector: object) -> int:
        """Validate one atomic selector before normal snapshot and eviction checks."""
        if not isinstance(selector, str) or not 40 <= len(selector) <= 59:
            raise ValueError("invalid selector length")
        suffix = selector[39:]
        if not suffix.isascii() or not suffix.isdecimal():
            raise ValueError("invalid selector suffix")
        alias = int(suffix)
        if self.bind(alias) != selector:
            raise ValueError("noncanonical or foreign selector")
        return alias

    def bind_payload(self, payload: _Payload) -> _Payload:
        self._check_session(self._root, payload["session"])
        body = payload.copy()
        del body["session"]
        return _map_payload(body, self.bind)

    def unbind_payload(self, payload: _Payload) -> _Payload:
        return {**_map_payload(payload, self.unbind), "session": self._session}

    def _check_session(self, root: Path, session: object) -> None:
        self._check_root(root)
        if type(session) is not str or session != self._session:
            raise ValueError("invalid or expired alias session")

    def encode(self, root: Path, reads: ReadProjections, payload: _Payload) -> _Payload:
        self._check_root(root)
        handles: dict[str, None] = {}

        def collect(handle: object) -> object:
            if not isinstance(handle, str) or not is_symbol_handle(handle):
                raise ValueError("invalid visible handle")
            handles[handle] = None
            return handle

        _map_payload(payload, collect)
        if len(handles) > self._capacity:
            raise ValueError("visible handles exceed alias capacity")
        indexed = reads.get_symbols_by_handles(tuple(handles))
        for handle in handles:
            if handle not in indexed or symbol_handle(indexed[handle].id) != handle:
                raise ValueError("visible handle does not resolve in this snapshot")

        with self._lock:
            for handle in handles:
                alias = self._aliases.get((handle, indexed[handle].id))
                if alias is not None:
                    self._identities.move_to_end(alias)
            aliases: dict[str, int] = {}
            for handle in handles:
                identity = (handle, indexed[handle].id)
                alias = self._aliases.get(identity)
                if alias is None:
                    alias = self._next
                    self._next += 1
                    self._identities[alias] = identity
                    self._aliases[identity] = alias
                aliases[handle] = alias
            while len(self._identities) > self._capacity:
                _, removed = self._identities.popitem(last=False)
                del self._aliases[removed]

        def replace(handle: Any) -> int:
            return aliases[handle]

        return {**_map_payload(payload, replace), "session": self._session}

    def _identity(self, alias: object) -> _Identity:
        if type(alias) is not int or alias not in self._identities:
            raise ValueError("invalid or evicted alias")
        return self._identities[alias]

    @staticmethod
    def _verify(reads: ReadProjections, identities: Sequence[_Identity]) -> None:
        indexed = reads.get_symbols_by_handles(tuple(handle for handle, _ in identities))
        for handle, stable_id in identities:
            if handle not in indexed or indexed[handle].id != stable_id:
                raise ValueError("stale alias")

    def decode(
        self, root: Path, reads: ReadProjections, session: object, symbols: list[object]
    ) -> tuple[str, ...]:
        self._check_session(root, session)
        if type(symbols) is not list or not 1 <= len(symbols) <= 8:
            raise ValueError("expected one to eight integer aliases")
        with self._lock:
            identities = tuple(self._identity(alias) for alias in symbols)
            self._verify(reads, identities)
        return tuple(handle for handle, _ in identities)

    def restore(self, root: Path, reads: ReadProjections, payload: _Payload) -> _Payload:
        self._check_session(root, payload.get("session"))
        body = payload.copy()
        del body["session"]
        identities: dict[_Identity, None] = {}

        def replace(alias: object) -> str:
            identity = self._identity(alias)
            identities[identity] = None
            return identity[0]

        with self._lock:
            restored = _map_payload(body, replace)
            self._verify(reads, tuple(identities))
        return restored
