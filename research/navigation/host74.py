"""Pause the next subprocess before launch in the installed server, outside the project."""

import json
import os
import sys
import time
from pathlib import Path
from threading import current_thread, main_thread
from typing import Any

from synapse.cli.main import main


def audit(event: str, args: tuple[Any, ...]) -> None:
    if event != "subprocess.Popen" or not log.exists():
        return
    command = [Path(str(arg)).name for arg in args[1][:2]]
    with log.open("a") as output:
        print(json.dumps([current_thread() is main_thread(), command]), file=output)
    deadline = time.monotonic() + 30
    while hold.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("Refresh was never released")
        time.sleep(0.01)


if __name__ == "__main__":
    log = Path(os.environ["REPLAY_LOG"])
    hold = log.with_suffix(".hold")
    sys.addaudithook(audit)
    raise SystemExit(main())
