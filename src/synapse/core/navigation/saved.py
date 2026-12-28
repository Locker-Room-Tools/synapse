"""Explicit saved-file definition lookup. Never publish graph edges."""

import asyncio
import json
import sqlite3
from pathlib import Path

from synapse.core.index import (
    ReadProjections,
    SymbolIndex,
    is_symbol_handle,
    read_verified_source_window,
)
from synapse.core.languages import GrammarNotInstalledError
from synapse.core.models import Symbol, SymbolKind
from synapse.core.navigation.budget import serialize
from synapse.core.navigation.render import render_definition
from synapse.core.semantics import (
    ClangPackage,
    DartPackage,
    LuaPackage,
    PhpPackage,
    SwiftPackage,
    bind,
)
from synapse.core.workspace import db_file_path


def _gap(reason: str) -> str:
    return serialize({"gap": reason})


async def inspect_swift_definition(
    root: Path, sourcekit_lsp: Path, file: str, line: int, column: int
) -> str:
    """Resolve a saved Swift identifier at its one-based line and UTF-8 byte column.

    Supply the exact trusted package root and external server executable.
    Return at most 1,024 UTF-8 bytes of JSON with a declaration or only gap.
    """
    return await _definition(root, sourcekit_lsp, file, line, column, by_symbol=False)


def _owner(reads: ReadProjections, key: str) -> Symbol | None:
    if is_symbol_handle(key):
        return reads.get_symbols_by_handles([key]).get(key)
    return reads.get_symbols_by_ids([key]).get(key)


async def inspect_swift_use(
    root: Path, sourcekit_lsp: Path, selector: str, line: int, column: int
) -> str:
    """Inspect one saved use inside the selected symbol, without graph expansion."""
    item = json.loads(
        await _definition(root, sourcekit_lsp, selector, line, column, by_symbol=True)
    )

    return render_definition(item, "saved-swift-definition")


async def inspect_clang_use(package: ClangPackage, selector: str, line: int, column: int) -> str:
    """Resolve a saved direct call to a function in an approved sibling header."""
    item = await _definition(package.snapshot.root, package, selector, line, column, by_symbol=True)
    return render_definition(json.loads(item), "saved-clangd-definition")


async def inspect_php_use(package: PhpPackage, selector: str, line: int, column: int) -> str:
    """Resolve a saved static method use inside an approved PHP symbol."""
    item = await _definition(package.snapshot.root, package, selector, line, column, by_symbol=True)
    return render_definition(json.loads(item), "saved-php-definition")


async def inspect_dart_use(package: DartPackage, selector: str, line: int, column: int) -> str:
    """Resolve a saved Dart call through an import prefix."""
    item = await _definition(package.snapshot.root, package, selector, line, column, by_symbol=True)
    return render_definition(json.loads(item), "saved-dart-definition")


async def inspect_lua_use(package: LuaPackage, selector: str, line: int, column: int) -> str:
    """Resolve the field of a saved Lua dot call."""
    item = await _definition(package.snapshot.root, package, selector, line, column, by_symbol=True)
    return render_definition(json.loads(item), "saved-lua-definition")


async def _definition(
    root: Path,
    backend: Path | PhpPackage | ClangPackage | DartPackage | LuaPackage,
    key: str,
    line: int,
    column: int,
    *,
    by_symbol: bool,
) -> str:
    try:
        package = SwiftPackage.capture(root, backend) if isinstance(backend, Path) else backend
    except PermissionError:
        return _gap("untrusted")
    except ValueError:
        return _gap("unsupported-package")
    except (OSError, RuntimeError):
        return _gap("unavailable")
    language = "php" if isinstance(package, PhpPackage) else "swift"
    if isinstance(package, (ClangPackage, DartPackage, LuaPackage)):
        language = package.language
    snap = package.snapshot
    hashes = dict(snap.hashes)

    def fresh(reads: ReadProjections) -> bool:
        if not isinstance(package, SwiftPackage):
            return reads.content_hashes_by_path(list(hashes)) == hashes
        return reads.all_content_hashes() == hashes

    try:
        index = SymbolIndex(db_file_path(root), read_only=True)
        with index.read_session() as reads:
            if not fresh(reads):
                return _gap("stale")
            owner = _owner(reads, key) if by_symbol else None
            if by_symbol and (owner is None or owner.language != language):
                return _gap("unknown-symbol")
        site = package.select(owner.file_path if owner else key, line, column)
        if not site:
            return _gap("unsupported-site")
        if owner and not owner.start_byte <= site.start < site.end <= owner.end_byte:
            return _gap("outside-symbol")
        async with asyncio.timeout(60):
            fact = await package.definition(site)
        if isinstance(fact, str):
            return _gap(fact)
        if fact.snapshot != snap or fact.site != site or fact.role != "reference":
            return _gap("stale")
        with index.read_session() as reads:
            if not fresh(reads):
                return _gap("stale")
            if owner and _owner(reads, key) != owner:
                return _gap("stale")
            binding = bind(reads, fact, package.current())
            handle = binding.handle
            if not handle or binding.gap != "unverified-site":
                return _gap(binding.gap or "unbound")
            target = reads.get_symbols_by_handles([handle])[handle]
            if target.language != language or (
                isinstance(package, (ClangPackage, DartPackage))
                and target.kind != SymbolKind.FUNCTION
            ):
                return _gap("unbound")
            if isinstance(package, LuaPackage) and target.kind != SymbolKind.METHOD:
                return _gap("unbound")
            window = read_verified_source_window(
                root,
                target,
                start_line=target.start_line,
                max_lines=5,
                content_hash=hashes[target.file_path],
            )
            if not window.slice:
                return _gap("stale" if window.stale else "unavailable")
            result = serialize(
                dict(
                    h=handle,
                    file=target.file_path,
                    line=target.start_line,
                    source=window.slice.text,
                    truncated=window.slice.truncated,
                    role="reference",
                    provider=snap.provider,
                )
            )
        if package.current() != snap:
            return _gap("stale")
        return result if len(result.encode()) <= 1024 else _gap("budget")
    except GrammarNotInstalledError:
        return _gap("unsupported")
    except TimeoutError:
        return _gap("timeout")
    except (OSError, EOFError, sqlite3.Error, RuntimeError, asyncio.LimitOverrunError):
        return _gap("unavailable")
    except (TypeError, KeyError, AttributeError, ValueError):
        return _gap("invalid-target")
