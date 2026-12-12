"""CLI for reviewing and reclaiming workspace SQLite storage."""

import json
from argparse import ArgumentParser, Namespace
from dataclasses import asdict

from synapse.core.cache import list_indexes, prune_index


def _cache(args: Namespace) -> int:
    entries = list_indexes(unused_days=args.unused_days, missing_days=args.missing_days)
    if args.missing_only:
        entries = [e for e in entries if e.state == "missing"]
    removed = set()
    if args.apply:
        removed = {
            e.workspace_id
            for e in entries
            if e.eligible
            and prune_index(e, unused_days=args.unused_days, missing_days=args.missing_days)
        }
    total = sum(e.size_bytes for e in entries)
    candidates = [e for e in entries if e.eligible]
    eligible = sum(e.size_bytes for e in candidates)
    freed = sum(e.size_bytes for e in entries if e.workspace_id in removed)
    if args.json:
        print(
            json.dumps(
                {
                    "total_bytes": total,
                    "eligible_bytes": eligible,
                    "removed_bytes": freed,
                    "indexes": [
                        dict(asdict(e), removed=e.workspace_id in removed) for e in entries
                    ],
                }
            )
        )
    else:
        for entry in entries:
            state = entry.state
            if entry.eligible:
                state = (
                    ("removed" if entry.workspace_id in removed else "skipped")
                    if args.apply
                    else f"{state} (candidate)"
                )
            age = f"{entry.age_days}d" if entry.age_days is not None else "?"
            print(
                f"{entry.size_bytes / 1e6:9.2f} MB  {age:>6}  {state:<20}"
                f"  {entry.path or entry.workspace_id}"
            )
        print(
            f"{len(entries)} indexes, {total / 1e6:.2f} MB total, "
            f"{len(candidates)} candidates ({eligible / 1e6:.2f} MB)"
        )
        if args.apply:
            print(f"Removed {len(removed)} indexes ({freed / 1e6:.2f} MB)")
        elif args.cache_action == "prune":
            print("Dry run. Add --apply to remove eligible databases.")
    return 0


def add_cache_parser(parser: ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="cache_action", required=True)
    for action in ("list", "prune"):
        command = actions.add_parser(action)
        command.set_defaults(func=_cache, apply=False)
        command.add_argument("--json", action="store_true")
        command.add_argument(
            "--missing-only", action="store_true", help="Only consider missing workspace paths"
        )
        command.add_argument(
            "--unused-days", type=int, default=30, help="Present root retention (default 30)"
        )
        command.add_argument(
            "--missing-days", type=int, default=7, help="Missing root retention (default 7)"
        )
        if action == "prune":
            command.add_argument(
                "--apply", action="store_true", help="Delete candidates after rechecking"
            )
