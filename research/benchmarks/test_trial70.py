"""Check the first-query assignment and replay boundaries."""

import json
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial import wire
from research.benchmarks.trial70 import TASKS, check_first, experiment, terms


def test_query_assignment_and_replay(tmp_path: Path) -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, len(TASKS) + 1):
            folder = tmp_path / str(task)
            folder.mkdir()
            groups = [trial.arm(s, task) for s in trial.sessions]
            assert groups[0] != groups[1] and groups[:2] == groups[2:][::-1]
            target, broad = terms(task, "target"), terms(task, "broad")
            assert len(target) == len(broad) == 4 and len(set(target) & set(broad)) == 2
            for session, group in zip(trial.sessions, groups, strict=True):
                query = terms(task, group)
                item = dict(action="orient", args=[wire(dict(terms=query))])
                (folder / session).write_text("{}\n" + wire(item) + "\n")
        case = dict(question="?", paths=["hidden"])
        setup = json.loads(trial.reply(case, "broad", 1, "show", []))
        assert setup["required_terms"] == terms(1, "broad") and "paths" not in setup
        check_first(tmp_path, trial)
        (tmp_path / "1/a").write_text('{}\n{"action":"read"}\n')
        with pytest.raises(ValueError, match="Changed initial"):
            check_first(tmp_path, trial)
