"""Offline, single-threaded comparison of fresh and incremental watch parsing."""

import argparse
import gc
import json
import os
import resource
import subprocess
import sys
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns
from unittest.mock import patch

from tree_sitter import Language, Parser, Tree

from research.engine.multi45 import APPEND, EDITS, prepare
from synapse.core.indexing import hash_source, parse_source, parser
from synapse.core.languages import detect_language

CALLER = "src/vs/platform/agentHost/node/copilot/copilotAgentSession.ts"
BLOCK = 4096
MAX_BYTES = 1 << 20
MAX_NODES = 200_000
MAX_CHANGE = 64 << 10


def point(data: bytes, offset: int) -> tuple[int, int]:
    return data.count(b"\n", 0, offset), offset - data.rfind(b"\n", 0, offset) - 1


def edit(tree: Tree, old: bytes, new: bytes) -> bool:
    """Replace a conservative span of whole lines, keeping UTF-8 and CRLF intact."""
    start = 0
    limit = min(len(old), len(new))
    while start + BLOCK <= limit and old[start : start + BLOCK] == new[start : start + BLOCK]:
        start += BLOCK
    start = old.rfind(b"\n", 0, start) + 1
    end, after = len(old), len(new)
    while min(end, after) - BLOCK >= start and old[end - BLOCK : end] == new[after - BLOCK : after]:
        end -= BLOCK
        after -= BLOCK
    newline = old.find(b"\n", end)
    extra = len(old) - end if newline == -1 else newline - end + 1
    end += extra
    after += extra
    if max(end, after) - start > MAX_CHANGE:
        return False
    tree.edit(start, end, after, point(old, start), point(old, end), point(new, after))
    return True


class RecentTree:
    """Retain one error-free syntax tree between simulated watch batches."""

    def __init__(self) -> None:
        self.entry: tuple[Path, Language, str, bytes, Tree] | None = None
        self.hit = False

    def parse(
        self, path: Path, grammar: Language, data: bytes, previous: str | None, digest: str
    ) -> Tree:
        reader = Parser(grammar)
        prior, self.entry = self.entry, None
        self.hit = False
        if len(data) > MAX_BYTES or b"\0" in data:
            return reader.parse(data)
        try:
            data.decode()
        except UnicodeDecodeError:
            return reader.parse(data)
        if prior and prior[:3] == (path, grammar, previous) and edit(prior[4], prior[3], data):
            tree = reader.parse(data, prior[4])
            self.hit = not tree.root_node.has_error
        if not self.hit:
            tree = reader.parse(data)
        if not tree.root_node.has_error and tree.root_node.descendant_count <= MAX_NODES:
            self.entry = path, grammar, digest, data, tree
        return tree


def replay(project: str, root: Path, repeat: int, mode: str, alternate: bool = False) -> None:
    if project == "vscode":
        target = root / CALLER
        before, after = "new Error", "new TypeError"
        export = "export function uniqueArrayTrial39(): number { return 39; }"
    else:
        relative, before, after = EDITS[project]
        target = root / relative
        export = APPEND[target.suffix]
    language = detect_language(target)
    assert language
    original = target.read_bytes()
    body = original.replace(before.encode(), after.encode(), 1)
    assert body != original
    states = {
        "body": body,
        "add": body + f"\n{export}\n".encode(),
        "remove": body,
        "restore": original,
    }
    targets = [target, target.with_name("copy" + target.suffix)] if alternate else [target]
    previous = {path: hash_source(original) for path in targets}
    cache = RecentTree()
    tree_cpu = 0

    class Instrument:
        def __init__(self, grammar: Language) -> None:
            self.grammar = grammar

        def parse(self, data: bytes) -> Tree:
            nonlocal tree_cpu
            started = process_time_ns()
            if variant == "reuse":
                tree = cache.parse(target, self.grammar, data, previous[target], digest)
            else:
                tree = Parser(self.grammar).parse(data)
            tree_cpu = process_time_ns() - started
            return tree

    with patch.object(parser, "Parser", Instrument):
        for step in range(repeat + 1):
            order = ["fresh", "reuse"] if mode == "paired" else [mode]
            if step % 4 in (2, 3):
                order.reverse()
            for (state, data), target in product(states.items(), targets):
                digest = hash_source(data)
                results = []
                for variant in order:
                    tree_cpu = 0
                    wall, cpu = perf_counter_ns(), process_time_ns()
                    results.append(parse_source(target, language, data, root))
                    elapsed, duration = process_time_ns() - cpu, perf_counter_ns() - wall
                    if step and mode == "paired":
                        print(
                            json.dumps(
                                dict(
                                    project=project,
                                    step=step,
                                    file=target.name,
                                    state=state,
                                    variant=variant,
                                    hit=variant == "reuse" and cache.hit,
                                    wall=duration / 1e6,
                                    cpu=elapsed / 1e6,
                                    tree=tree_cpu / 1e6,
                                )
                            )
                        )
                if results[0] != results[-1]:
                    raise ValueError(f"{project}/{step}/{state} differs from fresh parsing")
                del results
                previous[target] = digest
    if mode != "paired":
        gc.collect()
        rss = subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())])
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(
            json.dumps(
                dict(
                    project=project,
                    variant=mode,
                    rss_kib=int(rss),
                    peak_kib=peak // 1024 if sys.platform == "darwin" else peak,
                    size=len(original),
                    nodes=cache.entry[4].root_node.descendant_count if cache.entry else 0,
                )
            )
        )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("vscode", type=Path)
    cli.add_argument("archives", type=Path)
    cli.add_argument("--repeat", type=int, default=4)
    cli.add_argument("--project", choices=["vscode", *EDITS])
    cli.add_argument("--mode", choices=["paired", "fresh", "reuse"], default="paired")
    cli.add_argument("--alternate", action="store_true")
    args = cli.parse_args()
    if args.mode != "paired" and not args.project:
        cli.error("Use a separate process per project for memory measurements")
    for project in [args.project] if args.project else ["vscode", *EDITS]:
        if project == "vscode":
            replay(project, args.vscode.resolve(), args.repeat, args.mode, args.alternate)
        else:
            with TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                prepare(args.archives, project, root)
                replay(project, root, args.repeat, args.mode, args.alternate)


if __name__ == "__main__":
    main()
