"""Experimental stdio review of one trusted, quiet POSIX checkout."""

import argparse
import json
import os
import sqlite3
from dataclasses import dataclass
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
    _check_witnesses,
    _checkout,
    compact,
    impact,
    review,
)
from research.navigation.review_git import Git
from synapse.core.index import SymbolIndex
from synapse.core.indexing import copy_workspace_seed, index_workspace
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens
from synapse.core.workspace import data_dir_path, db_path

# Leave space for the transport envelope on both initial and follow-up pages.
_PAGE_BUDGET = INSPECT_DEFAULT_TOKEN_BUDGET - 64


def _wire(data: dict[str, Any]) -> str:
    data.setdefault("coverage", {"scope": "selected rows", "exhaustive": False})
    data["payload_complete"] = False
    result = json.dumps(data, separators=(",", ":"))
    if estimate_tokens(result) > INSPECT_DEFAULT_TOKEN_BUDGET:
        return _wire({"rejected": "reply exceeds budget"})
    return result


@dataclass(slots=True)
class ReviewSession:
    root: Path
    base: str
    donor: Path | None
    checkout: Checkout | None = None
    index: SymbolIndex | None = None
    cached: tuple[str | None, str, Details] | None = None
    invalidated: bool = False

    def project(self, page: str | None) -> tuple[str, Details]:
        if self.invalidated:
            raise CheckoutChanged("restart required")
        if self.index is None:
            self.checkout = _checkout(self.root, self.base, Git())
            target = db_path(self.root)
            self.invalidated = True
            reused = self.donor is not None and copy_workspace_seed(self.root, self.donor, target)
            stats = index_workspace(self.root, force=not reused)
            if stats.failed_files:
                raise ValueError("incomplete index")
            self.index = SymbolIndex(target, read_only=True)
            self.invalidated = False

        assert self.checkout is not None
        if self.cached and self.cached[0] == page:
            _, first, details = self.cached
            with self.index.read_session() as reads:
                _check_witnesses(self.root, details.witnesses, reads)
            if _checkout(self.root, self.base, Git()) != self.checkout:
                raise CheckoutChanged("checkout changed since indexing")
            return first, details

        self.cached = None
        details = Details()
        report = impact(
            self.root, self.base, self.index, details, page=page, expected_checkout=self.checkout
        )
        first = compact(report, details.snapshot, budget=_PAGE_BUDGET)
        # Shared sources are counted once. Retain at most one small page per server.
        sizes = {
            id(lines): len(lines.data)
            for sides in details.sources.values()
            for lines, _ in sides.values()
        }
        if sum(sizes.values()) <= 4 * 1024 * 1024:
            self.cached = page, first, details
        return first, details


def _reply(
    session: ReviewSession,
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
    try:
        first, details = session.project(page)
        if selectors and snapshot:
            first = review(
                first, details, snapshot, selectors, local_tables=True, budget=_PAGE_BUDGET
            )
    except CheckoutChanged:
        session.invalidated = True
        session.cached = None
        return _wire({"rejected": "checkout changed, restart review"})
    except (OSError, ValueError, sqlite3.Error):
        return _wire({"rejected": "invalid page or Git review unavailable"})
    return _wire(json.loads(first))


def create_server(session: ReviewSession) -> FastMCP:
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
            return _reply(session, page, snapshot, selectors)

    return server


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--base", default="HEAD")
    cli.add_argument("--fresh", action="store_true", help="Skip verified workspace index reuse")
    args = cli.parse_args()
    root = args.root.resolve(strict=True)
    donor = None if args.fresh else data_dir_path(root)
    with TemporaryDirectory() as store:
        os.environ.update(SYNAPSE_DATA_DIR=store, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        session = ReviewSession(root, args.base, donor)
        create_server(session).run(transport="stdio")


if __name__ == "__main__":
    main()
