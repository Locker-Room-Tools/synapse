"""CLI for reviewing and reclaiming workspace SQLite storage."""

import json
from argparse import ArgumentParser, Namespace
from contextlib import suppress
from dataclasses import asdict, replace

from synapse.cli.updates import _interactive
from synapse.core.cache import CachePolicy, cache_policy, list_indexes, plan_eviction, prune_index
from synapse.core.workspace import data_root


def maybe_offer_cleanup(args: Namespace) -> None:
    if not _interactive() or any(
        getattr(args, flag, False) for flag in ("offline", "dry_run", "json")
    ):
        return
    with suppress(OSError, EOFError, KeyboardInterrupt):
        if (data_root() / "cache-policy.json").exists():
            return
        reply = input(
            "Allow daily cleanup of inactive SQLite indexes across all workspaces? "
            "Keep 30 days (7 for missing paths), evict oldest after 1 day above 5 GB. [y/N] "
        )
        CachePolicy(enabled=reply.strip().lower() in {"y", "yes"}).save()


def _auto(args: Namespace) -> int:
    policy = cache_policy() or CachePolicy()
    if args.enable:
        policy = CachePolicy(
            True,
            policy.max_gb if args.max_gb is None else args.max_gb,
            policy.unused_days if args.unused_days is None else args.unused_days,
            policy.missing_days if args.missing_days is None else args.missing_days,
        )
        policy.save()
    elif any(value is not None for value in (args.max_gb, args.unused_days, args.missing_days)):
        raise ValueError("Use --enable to configure automatic cleanup")
    elif args.disable:
        policy = replace(policy, enabled=False)
        policy.save()
    if args.json:
        print(json.dumps(asdict(policy)))
    else:
        status = "enabled" if policy.enabled else "disabled"
        print(
            f"Automatic cleanup {status}. Soft limit {policy.max_gb} GB, "
            f"retention {policy.unused_days} days ({policy.missing_days} for missing paths)."
        )
    return 0


def _cache(args: Namespace) -> int:
    entries = list_indexes(unused_days=args.unused_days, missing_days=args.missing_days)
    if args.missing_only:
        entries = [e for e in entries if e.state == "missing"]
    limit = args.max_gb * 10**9 if args.max_gb is not None else None
    entries = plan_eviction(entries, max_bytes=limit)
    removed = set()
    if args.apply:
        removed = {
            e.workspace_id
            for e in entries
            if e.eligible
            and prune_index(
                e, unused_days=1 if limit else args.unused_days, missing_days=args.missing_days
            )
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
    for action in ("list", "prune", "auto"):
        command = actions.add_parser(action)
        command.set_defaults(func=_cache, apply=False)
        command.add_argument("--json", action="store_true")
        options = command.add_mutually_exclusive_group()
        options.add_argument("--max-gb", type=int, help="Soft limit in decimal gigabytes")
        if action == "auto":
            toggle = command.add_mutually_exclusive_group()
            toggle.add_argument(
                "--enable", action="store_true", help="Enable daily background cleanup"
            )
            toggle.add_argument("--disable", action="store_true", help="Disable background cleanup")
            command.set_defaults(func=_auto)
        else:
            options.add_argument(
                "--missing-only", action="store_true", help="Only consider missing workspace paths"
            )
        command.add_argument(
            "--unused-days",
            type=int,
            default=None if action == "auto" else 30,
            help="Present root retention (default 30)",
        )
        command.add_argument(
            "--missing-days",
            type=int,
            default=None if action == "auto" else 7,
            help="Missing root retention (default 7)",
        )
        if action == "prune":
            command.add_argument(
                "--apply", action="store_true", help="Delete candidates after rechecking"
            )
