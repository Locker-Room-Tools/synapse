"""Observe the installed monitor's state transitions and Roslyn launches."""

import os
import sys
from pathlib import Path
from threading import current_thread, main_thread
from time import monotonic
from typing import Any
from unittest.mock import patch

from synapse.cli.main import main
from synapse.core.semantics import CallBatch, Snapshot
from synapse.core.watch import SemanticWorkspace


def record(event: str, generation: str = "-") -> None:
    with Path(os.environ["REPLAY_LOG"]).open("a") as log:
        print(event, generation, monotonic(), file=log)


class Observed(SemanticWorkspace):
    def __setattr__(self, name: str, value: object) -> None:
        if name == "_requested":
            if isinstance(value, Snapshot):
                record("scheduled", value.generation)
            elif getattr(self, "_requested", None) is not None and self._published is None:
                assert self._requested is not None
                record("failed" if self.error else "cancelled", self._requested.generation)
        elif name == "_calls" and isinstance(value, CallBatch):
            record("published", value.snapshot.generation)
        super().__setattr__(name, value)


def audit(event: str, args: tuple[Any, ...]) -> None:
    if event == "subprocess.Popen":
        command = list(map(str, args[1]))
        if len(command) > 1 and Path(command[1]).name == "RoslynProject.dll":
            assert current_thread() is not main_thread() or command[-1] == "--info"
            record(command[-1])


if __name__ == "__main__":
    sys.addaudithook(audit)
    with patch("synapse.core.watch.project.SemanticWorkspace", Observed):
        try:
            raise SystemExit(main())
        finally:
            record("shutdown")
