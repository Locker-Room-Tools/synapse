"""Capture offline Cargo library and unit-test labels with the cycle 50 checker."""

import json
import os
import subprocess
import sys
import tomllib
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from research.engine.rust50 import Site, declarations, extract


def capture(
    root: Path, output: Path, tests: bool, defaults: bool, *, feature: str | None = None
) -> None:
    command = ["cargo", "rustc", "--offline", "--locked", "--lib"]
    if tests:
        command.extend(["--profile", "test"])
    if not defaults:
        command.append("--no-default-features")
    if feature:
        command.extend(["--features", feature])
    sources = {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "src").rglob("*.rs")}
    with TemporaryDirectory() as work, output.with_suffix(".log").open("wb") as log:
        hir, thir = Path(work) / "hir-tree", Path(work) / "thir-flat"
        for path in (hir, thir):
            with path.open("wb") as stream:
                subprocess.run(
                    [*command, "--", f"-Zunpretty={path.name}"],
                    cwd=root,
                    env=dict(os.environ, RUSTC_BOOTSTRAP="1"),
                    stdout=stream,
                    stderr=log,
                    check=True,
                )
        functions = declarations(hir, {k: v.splitlines(keepends=True) for k, v in sources.items()})
        ambiguous: set[Site] = set()
        labels = extract(sources, hir, thir, ambiguous=ambiguous)
    output.write_text(
        json.dumps(
            dict(
                command=command,
                ambiguous=sorted(ambiguous),
                declarations=[asdict(d) for d in functions.values()],
                calls=[[key, asdict(call)] for key, call in labels.calls.items()],
                excluded=labels.excluded,
            )
        )
    )


def main(base: Path) -> None:
    folder = base / "labels"
    folder.mkdir(exist_ok=True)
    for root in sorted((base / "crates").iterdir()):
        package = tomllib.loads((root / "Cargo.toml").read_text())["package"]["name"]
        if package == "hashbrown":
            capture(root, folder / "hashbrown.lib.rayon.json", False, True, feature="rayon")
        for tests, mode in ((False, "lib"), (True, "test")):
            for defaults, features in ((True, "default"), (False, "minimal")):
                output = folder / f"{package}.{mode}.{features}.json"
                start = monotonic()
                try:
                    capture(root, output, tests, defaults)
                except (subprocess.CalledProcessError, ValueError) as error:
                    output.unlink(missing_ok=True)
                    print(output.stem, "unavailable", error, flush=True)
                else:
                    print(output.stem, round(monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
