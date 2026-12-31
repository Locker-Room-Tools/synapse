"""Shell navigation over the same bounded evidence as MCP."""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from argparse import ArgumentParser, Namespace, RawDescriptionHelpFormatter, _SubParsersAction
from pathlib import Path
from typing import Any

from synapse.core.index import SymbolIndex
from synapse.core.lifecycle import ensure_navigation_ready
from synapse.core.navigation import (
    MAX_SYMBOLS,
    MAX_TERMS,
    InspectRequest,
    OrientRequest,
    inspect_symbols,
    orient_workspace,
    resolve_call_use,
)
from synapse.core.trust import workspace_argument
from synapse.core.watch import PathOwners, shared
from synapse.core.workspace import db_path, detect_workspace_root
from synapse.mcp.workspace import select_workspace

_STDIN_LIMIT = 65536
_NAMES = {
    "h": "handle",
    "n": "name",
    "k": "kind",
    "f": "file",
    "l": "line",
    "q": "qualified_name",
    "m": "match",
    "t": "term",
    "ep": "entrypoint",
    "in": "trusted_in",
    "d": "declarations",
    "p": "path",
    "s": "signal",
    "r": "references",
    "i": "imports",
    "x": "examples",
    "sig": "signature",
    "res": "resolution",
    "conf": "confidence",
    "use": "usage_kind",
}


def _named_page(raw: str) -> dict[str, Any]:
    """Expand only known records. Term and coverage keys are data, not field codes."""
    page: dict[str, Any] = json.loads(raw)
    files = page.pop("files", [])
    matches = page.pop("match_fields", [])
    groups = page.pop("group_fields", [])
    sites = page.pop("site_fields", [])

    def record(row: dict[str, Any] | list[Any], fields: list[str] | None = None) -> dict[str, Any]:
        # Optional trailing fields are absent on the compact wire.
        pairs = row.items() if isinstance(row, dict) else zip(fields or [], row, strict=False)
        return {_NAMES.get(k, k): files[v] if k == "f" and v is not None else v for k, v in pairs}

    if "handle_hint" in page:
        page["handle_hint"] = "Copy the full handle from orient. Retry only the missing symbol."
    if "budget" in page:
        page["core_budget"] = page.pop("budget")
    for key in ("matches", "weak", "file_matches", "continuations", "symbols"):
        if key in page:
            page[key] = [record(row, matches) for row in page[key]]
    if "map" in page:
        overview = page["map"]
        for key in ("areas", "entrypoints", "bridges"):
            if key in overview:
                overview[key] = [record(row) for row in overview[key]]
        for bridge in overview.get("bridges", []):
            bridge["from"] = overview["areas"][bridge.pop("a")]["path"]
            bridge["to"] = overview["areas"][bridge.pop("b")]["path"]
    for key in ("window", "definition"):
        if key in page:
            page[key] = record(page[key])
    for symbol in page.get("symbols", []):
        if "parent" in symbol:
            symbol["parent"] = record(symbol["parent"])
        for key in ("siblings", "children", "class_peers"):
            if key in symbol:
                rows = symbol[key]
                if isinstance(rows, dict):
                    symbol[key] = page["symbols"][rows["from"]][key]
                else:
                    symbol[key] = [record(row) for row in rows]
        if "hypotheses" in symbol:
            symbol["hypotheses"] = [record(site, sites) for site in symbol["hypotheses"]]
        for key in ("callers", "callees", "refs_in", "refs_out"):
            if key not in symbol:
                continue
            symbol[key] = [record(row, groups) for row in symbol[key]]
            for group in symbol[key]:
                group["sites"] = [record(site, sites) for site in group["sites"]]
                if "more" in group:
                    group["sites_omitted"] = group.pop("more")
    return page


def _symbols(values: list[str]) -> tuple[str, ...]:
    if values == ["-"]:
        text = sys.stdin.read(_STDIN_LIMIT + 1)
        if len(text) > _STDIN_LIMIT:
            raise ValueError(f"stdin exceeds {_STDIN_LIMIT} characters. Split the batch.")
        if text.lstrip().startswith(("[", "{", '"')):
            try:
                values = json.loads(text)
            except (ValueError, RecursionError) as exc:
                raise ValueError("Expected a JSON array of handles or one per line.") from exc
            if not isinstance(values, list):
                raise ValueError("Select handles first, e.g. jq -r '.matches[].handle'")
        else:
            values = text.splitlines()
    if not 1 <= len(values) <= MAX_SYMBOLS:
        raise ValueError(f"inspect expects 1-{MAX_SYMBOLS} symbols. Check or split the batch.")
    if any(not isinstance(s, str) or not s.strip() or s == "-" for s in values):
        raise ValueError("Pass nonempty handles or stable IDs. Use - alone to read stdin.")
    return tuple(values)


def _navigate(args: Namespace) -> int:
    request: OrientRequest | InspectRequest
    position: tuple[int, int] | None = None
    if args.command == "orient":
        if len(args.terms) > MAX_TERMS:
            raise ValueError(f"orient accepts at most {MAX_TERMS} terms")
        request = OrientRequest(tuple(args.terms), path_scope=args.path_scope, packed=True)
    else:
        symbols = _symbols(args.symbols)
        if args.definition is not None:
            match = re.fullmatch(r"([1-9][0-9]{0,8}):([1-9][0-9]{0,8})", args.definition)
            if not match or len(symbols) != 1 or symbols[0].startswith("u_"):
                raise ValueError(
                    "Use one caller and --definition LINE:COLUMN. Copy the positive UTF-8 "
                    "byte column from --line's window.calls."
                )
            position = int(match[1]), int(match[2])
            candidate = workspace_argument(args.workspace or ".")
            if str(candidate) != str(candidate.resolve()):
                raise ValueError("Use the exact, unlinked workspace for --definition.")
        request = InspectRequest(
            symbols, line=position[0] if position else args.line, share_siblings=True
        )
    try:
        root = ensure_navigation_ready(args.workspace or detect_workspace_root())
        index = SymbolIndex(db_path(root), read_only=True)
        if isinstance(request, OrientRequest):
            raw = orient_workspace(index, request, workspace_root=root)
        elif position:
            caller = request.symbols[0]
            raw = shared.shared_definition(root, caller, *position) or resolve_call_use(
                index, select_workspace(root, None, ()) or PathOwners(root, {}), caller, *position
            )
        else:
            raw = inspect_symbols(index, request, workspace_root=root)
    except (OSError, sqlite3.Error) as exc:
        raise ValueError(str(exc)) from exc

    page = _named_page(raw)
    print(json.dumps(page, separators=(",", ":")) if args.json else json.dumps(page, indent=2))
    return 0


def add_navigation_parsers(subparsers: _SubParsersAction[ArgumentParser]) -> None:
    """Register the two shell entry points."""
    orient = subparsers.add_parser(
        "orient",
        help="Find symbols and files or show a repository map",
        description="Rank literal names and paths. Omit terms for the repository map.",
        formatter_class=RawDescriptionHelpFormatter,
        allow_abbrev=False,
        epilog="""  synapse orient checkout save --json |
    jq -r '.matches[] | select(.file | startswith("app/")) | .handle' |
    synapse inspect - --json

Filter .matches by .name, .file or .line. Pass the same --workspace to both
commands. Check weak, unmatched_terms and coverage. Narrow with --path-scope
or split into batches of 1-8 handles before piping to inspect.
Empty or partial results exit 0. Invalid requests exit 2 with errors on stderr.""",
    )
    orient.add_argument(
        "terms", nargs="*", metavar="TERM", help=f"Up to {MAX_TERMS} names or paths"
    )
    orient.add_argument("--path-scope", metavar="PATH", help="Limit to a workspace-relative path")

    inspect = subparsers.add_parser(
        "inspect",
        help="Read source, relations or a trusted call definition",
        description="Inspect handles from orient or pass a src.next continuation alone.",
        formatter_class=RawDescriptionHelpFormatter,
        allow_abbrev=False,
        epilog="""  synapse inspect HANDLE --json | jq '.symbols[].callees'
  synapse inspect - --json < handles.json

For a trusted App.cs with one pick call on line 4 of quote, use jq.
  h=$(synapse orient quote --json |
    jq -er '.matches[] | select(.file == "App.cs" and .name == "quote") | .handle') &&
  col=$(synapse inspect "$h" --line 4 --json |
    jq -er '(.window // error(.window_rejected)).calls[]?
      | select(.name == "pick") | .column') &&
  synapse inspect "$h" --definition "4:$col" --json

For trusted JVM projects on POSIX, use synapse backend select java src or
synapse backend select kotlin src. If window.calls is absent, count UTF-8 bytes
to the start of the invoked name (first column is 1).

Copy the 1-based UTF-8 byte column from window.calls. Check definition.handle,
file, line and provider or definition_rejected. On stale, let the watcher
refresh and repeat --line. For untrusted or unavailable, check
synapse trust status . and synapse backend list --workspace .
Pass .symbols[].src.next alone for more source. Check coverage, missing,
continuation_rejected and window_rejected. Gaps exit 0. Invalid requests
exit 2 with diagnostics on stderr. Split stdin into batches of 1-8 handles.""",
    )
    inspect.add_argument(
        "symbols",
        nargs="+",
        metavar="SYMBOL",
        help=f"1-{MAX_SYMBOLS} handles or stable IDs. Use - for stdin (lines or JSON array)",
    )
    location = inspect.add_mutually_exclusive_group()
    location.add_argument("--line", type=int, help="Show verified source around a line (1-based)")
    location.add_argument(
        "--definition", metavar="LINE:COLUMN", help="Resolve one saved call in a trusted project"
    )
    for parser in (orient, inspect):
        parser.add_argument(
            "--workspace",
            type=Path,
            metavar="DIR",
            help="Exact root (default nearest Git root or current directory)",
        )
        parser.add_argument(
            "--json", action="store_true", help="Emit single-line JSON on stdout (default indented)"
        )
        parser.set_defaults(func=_navigate)
