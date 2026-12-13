"""Compare isolated builds, certified copies and repeated pages on the pinned Git reviews."""

import json
import os
import time
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation import review_mcp
from research.navigation.review_accuracy import git
from research.navigation.review_cases import CASES
from research.navigation.review_mcp import ReviewSession, _reply
from synapse.core.indexing import index_workspace
from synapse.core.workspace import data_dir_path


def measure(root: Path, base: str, donor: Path | None) -> tuple[list[str], dict[str, float]]:
    session = ReviewSession(root, base, donor)
    with patch.object(review_mcp, "index_workspace", wraps=index_workspace) as build:
        start = time.perf_counter()
        first = _reply(session, None, None, None)
        startup = time.perf_counter() - start
        build.assert_called_once_with(root, force=donor is None)
    data = json.loads(first)
    assert data["symbols"] and session.cached
    selectors = [str(i) for i in range(min(3, len(data["symbols"])))]
    replies = []
    times: dict[str, float] = {"first": round(1000 * startup, 1)}
    for cached in (True, False):
        durations = []
        for _ in range(3):
            if not cached:
                session.cached = None
            start = time.perf_counter()
            reply = _reply(session, None, data["snapshot"], selectors)
            durations.append(time.perf_counter() - start)
            assert "rows" in json.loads(reply)
            replies.append(reply)
        times["cached" if cached else "recomputed"] = round(1000 * median(durations), 1)
    assert len(set(replies)) == 1
    return [first, replies[0]], times


def main() -> None:
    os.environ.update(GIT_ALLOW_PROTOCOL="file", SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
    with TemporaryDirectory() as tmp:
        store = Path(tmp).resolve()
        root = store / "repo"
        git(Path.cwd(), "clone", "-q", "--no-checkout", str(Path.cwd()), str(root))
        for i, (sha, case) in enumerate(CASES.items()):
            git(root, "-c", "core.hooksPath=/dev/null", "checkout", "-q", "--detach", sha)
            os.environ["SYNAPSE_DATA_DIR"] = str(store / sha)
            assert not index_workspace(root, force=True).failed_files
            donor = data_dir_path(root)
            results = {}
            replies = []
            for reuse in (bool(i % 2), not i % 2):
                mode = "reuse" if reuse else "fresh"
                os.environ["SYNAPSE_DATA_DIR"] = str(store / f"{sha}-{mode}")
                reply, results[mode] = measure(root, case.base, donor if reuse else None)
                replies.append(reply)
            assert replies[0] == replies[1]
            print(json.dumps(dict(commit=sha, **results)), flush=True)


if __name__ == "__main__":
    main()
