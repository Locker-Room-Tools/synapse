"""Experimental stdio review of one trusted, quiet POSIX checkout."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Any

from mcp.server.fastmcp import FastMCP

from research.navigation.change_impact import (
    MAX_FILES,
    Checkout,
    CheckoutChanged,
    Details,
    _checkout,
    compact,
    impact,
    review,
)
from research.navigation.review_git import Git
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens
from synapse.core.workspace import db_file_path

# Leave space for the transport envelope on both initial and follow-up pages.
_PAGE_BUDGET = INSPECT_DEFAULT_TOKEN_BUDGET - 64


def _wire(data: dict[str, Any]) -> str:
    data.setdefault("coverage", {"scope": "selected rows", "exhaustive": False})
    data["payload_complete"] = False
    result = json.dumps(data, separators=(",", ":"))
    if estimate_tokens(result) > INSPECT_DEFAULT_TOKEN_BUDGET:
        return _wire({"rejected": "reply exceeds budget"})
    return result


def _reply(
    root: Path,
    base: str,
    checkout: Checkout,
    index: SymbolIndex,
    page: str | None,
    snapshot: str | None,
    selectors: list[str] | None,
) -> str:
    if (
        (selectors is None) != (snapshot is None)
        or (snapshot is not None and len(snapshot) != 24)
        or (
            selectors is not None
            and (not 1 <= len(selectors) <= 8 or any(len(s) > 80 for s in selectors))
        )
        or (page is not None and not 1 <= len(page) <= MAX_FILES * 37)
    ):
        return _wire({"rejected": "invalid review request"})
    details = Details()
    try:
        report = impact(root, base, index, details, page=page, expected_checkout=checkout)
        first = compact(report, details.snapshot, budget=_PAGE_BUDGET)
        if selectors and snapshot:
            first = review(
                first, details, snapshot, selectors, local_tables=True, budget=_PAGE_BUDGET
            )
    except CheckoutChanged:
        return _wire({"rejected": "checkout changed, restart review"})
    except (OSError, ValueError):
        return _wire({"rejected": "invalid page or Git review unavailable"})
    return _wire(json.loads(first))


def create_server(root: Path, base: str, checkout: Checkout, index: SymbolIndex) -> FastMCP:
    server = FastMCP("synapse-review-experiment")
    lock = Lock()

    @server.tool(structured_output=False)
    def synapse_review(
        page: str | None = None,
        snapshot: str | None = None,
        selectors: list[str] | None = None,
    ) -> str:
        """Review net changes and candidate tests in the pinned checkout. Restart after edits.
        Start empty. Pass next_files or one next_symbols value as page. Rows are zero-based.
        Keep page and send its snapshot with 1-8 selectors: "ROW" for changed source and paths,
        "ROW:before:LINE" or "ROW:after:LINE" for next source, or next_paths alone for more paths.
        Each reply owns its groups and sites. Direct and indirect are exact/scoped call paths.
        Unverified hints are never traversed. Gaps and limits mean coverage is partial.
        """
        with lock:
            return _reply(root, base, checkout, index, page, snapshot, selectors)

    return server


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--base", default="HEAD")
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    with TemporaryDirectory() as store:
        os.environ.update(SYNAPSE_DATA_DIR=store, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        checkout = _checkout(root, args.base, Git())
        stats = index_workspace(root, force=True)
        if stats.failed_files or _checkout(root, args.base, Git()) != checkout:
            cli.error("Incomplete index or checkout changed during indexing")
        index = SymbolIndex(db_file_path(root), read_only=True)
        create_server(root, args.base, checkout, index).run(transport="stdio")


if __name__ == "__main__":
    main()
