"""Measure parse CPU and compare complete parsed values across revisions."""

import argparse
import hashlib
import json
import os
import pickle
from pathlib import Path
from time import process_time

from synapse.core.indexing import iter_source_files, parse_source
from synapse.core.languages import detect_language


def measure(root: Path, snapshots: Path | None, verify: bool) -> None:
    elapsed = 0.0
    count = symbols = references = 0
    if snapshots:
        snapshots.mkdir(parents=True, exist_ok=True)
    for path in iter_source_files(root):
        language = detect_language(path)
        assert language
        source = path.read_bytes()
        start = process_time()
        parsed = parse_source(path, language, source, root)
        elapsed += process_time() - start
        count += 1
        symbols += len(parsed.symbols)
        references += len(parsed.references)
        if snapshots:
            key = hashlib.sha256(path.relative_to(root).as_posix().encode()).hexdigest()
            snapshot = snapshots / key
            if verify:
                if parsed != pickle.loads(snapshot.read_bytes()):
                    raise ValueError(f"Different parse for {path}")
            else:
                snapshot.write_bytes(pickle.dumps(parsed))
    print(json.dumps(dict(files=count, symbols=symbols, references=references, cpu=elapsed)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--snapshots", type=Path, help="Local trusted pickle directory")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify and not args.snapshots:
        parser.error("--verify needs --snapshots")
    os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
    measure(args.root.resolve(strict=True), args.snapshots, args.verify)
