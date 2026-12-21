"""Exercise the same core contract with the direct Roslyn point control."""

import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from research.navigation.evidence09 import CALLER, LIBRARY
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_backend_target
from synapse.core.semantics import Evidence, Location, Snapshot
from synapse.core.workspace import db_path


def location(value: dict[str, Any]) -> Location:
    return Location(value["file"], value["start"], value["end"], tuple(value["utf16"]))


def run(helper: Path) -> None:
    with (
        TemporaryDirectory() as temp,
        subprocess.Popen(
            ["dotnet", str(helper)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as proc,
    ):
        assert proc.stdin and proc.stdout
        root = Path(temp)
        previous: tuple[Evidence, ...] = ()
        for generation, library in enumerate(
            (LIBRARY, LIBRARY.replace("IService Create", "Service Create"))
        ):
            sources = {"library.cs": library, "caller.cs": CALLER}
            data = {k: v.encode() for k, v in sources.items()}
            for file, raw in data.items():
                (root / file).write_bytes(raw)
            stats = index_workspace(root)
            assert not stats.failed_files
            positions = [m.start() for m in re.finditer(rb"Run", data["caller.cs"])]
            print(
                json.dumps(dict(sources=sources, positions=positions)), file=proc.stdin, flush=True
            )
            result = json.loads(proc.stdout.readline())
            assert not result["missing"]
            snapshot = Snapshot.capture(
                root,
                data,
                provider="Roslyn",
                version=result["provider"],
                build="net11.0",
                generation=str(generation),
            )
            index = SymbolIndex(db_path(root), read_only=True)
            facts = tuple(
                Evidence(
                    snapshot,
                    location(f["site"]),
                    f["role"],
                    f["display"],
                    tuple(map(location, f["targets"])),
                )
                for f in result["facts"]
            )

            def current(value: Snapshot = snapshot) -> Snapshot:
                return value

            for fact in previous + facts:
                binding, reply = inspect_backend_target(
                    index, (fact,), workspace_root=root, current=current
                )
                if fact.snapshot != snapshot:
                    assert binding.gap == "stale" and reply is None
                else:
                    assert (
                        binding.role == fact.role
                        and reply
                        and json.loads(reply)["symbols"][0]["h"] == binding.handle
                    )
            assert facts[1].symbol == ("Service.Run(int)" if generation else "IService.Run(int)")
            assert facts[-1].symbol == "Service.Run(string)"
            assert sum(f.role == "candidate" for f in facts) == 1 - generation
            assert facts[1].site.start != facts[1].site.original[0]
            print(generation, [(fact.role, fact.symbol) for fact in facts])
            previous = facts
        proc.stdin.close()
        assert proc.wait(timeout=10) == 0


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
