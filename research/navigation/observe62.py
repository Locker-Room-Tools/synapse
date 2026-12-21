"""Run the installed CLI with the cycle 60 subprocess observer only."""

import sys
from pathlib import Path

from synapse.cli.main import main

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).resolve().parents[2]))
    from research.navigation.host60 import audit

    sys.addaudithook(audit)
    raise SystemExit(main())
