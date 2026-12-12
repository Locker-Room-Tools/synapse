"""Private detached watcher entry point without the CLI and MCP dependency graph."""

from argparse import ArgumentParser

from synapse.core.watch import WatchAlreadyRunning, run_watch_foreground


def main() -> None:
    parser = ArgumentParser()
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--poll-interval", type=int)
    args = parser.parse_args()
    try:
        run_watch_foreground(args.workspace, poll_interval_s=args.poll_interval)
    except WatchAlreadyRunning:
        # A concurrent initializer owns the watch. The parent verifies its readiness.
        return


if __name__ == "__main__":
    main()
