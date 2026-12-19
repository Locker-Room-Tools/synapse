"""Exercise offline helper replacement in a disposable host directory."""

import asyncio
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation.native34 import labels, paths, prepare, validate
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

# Only mutate the disposable copies created by prepare().
BROKEN = {
    "go": (
        "bin/synapse-go",
        """#!/bin/sh
echo '{"Protocol":"synapse-go/0","Compiler":"go","GOOS":"darwin","GOARCH":"arm64"}'
""",
    ),
    "rust": ("bin/rust-analyzer", "#!/bin/sh\necho 'rust-analyzer fixture'\n"),
    "csharp": ("roslyn/RoslynProject.dll", "invalid assembly"),
    "typescript": ("typescript/calls.cjs", 'process.stdout.write("synapse-typescript/1")'),
    "python": ("pyright/package.json", '{"name":"pyright","version":"0.0.0"}'),
}


async def run(cache: Path, base: Path) -> None:
    python = cache / "cycle51/venv/bin/python"
    data = base / "data"
    data.mkdir()
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    stage = base / "stage"
    prepare(cache, base, stage, cache / "cycle46/csharp/out/bin/RoslynProject/release")
    assert not any(data.iterdir())
    rows = labels()
    ids: dict[str, dict[str, str]] = {lang: {} for lang in BROKEN}

    async def check(state: str) -> dict[str, list[str]]:
        results = {}
        for lang in BROKEN:
            root = base / lang
            cases = [c for c in rows if c.language == lang]
            pair = [cases[0], next(c for c in cases if c.sites == "-")]
            for case in pair:
                validate(root, case)
            result = await paths(
                python, root, pair, state == "ready", ids[lang], grant=state != "untrusted"
            )
            assert result[0] in ("hit", "miss") and result[1] == "miss", result
            results[lang] = result
        print(state, results)
        return results

    try:
        baseline = await check("missing")
        (data / "bin").mkdir(exist_ok=True)
        marker = data / "bin/unrelated"
        marker.write_bytes(b"keep")
        for item in (
            "bin/synapse-go",
            "bin/rust-analyzer",
            "scip",
            "roslyn",
            "typescript",
            "pyright",
        ):
            source = stage / item
            files = [source] if source.is_file() else list(source.rglob("*"))
            print(item, "bytes", sum(p.stat().st_size for p in files if p.is_file()))
            assert not (data / item).exists()
            source.rename(data / item)
        for lang, (name, content) in BROKEN.items():
            entry = data / name
            entry.rename(stage / lang)
            entry.write_text(content)
            if name.startswith("bin/"):
                entry.chmod(0o700)
        assert await check("incompatible") == baseline
        assert marker.read_bytes() == b"keep"
        for lang, (name, _) in BROKEN.items():
            (stage / lang).replace(data / name)
        assert await check("untrusted") == baseline
        assert await check("ready") == dict.fromkeys(BROKEN, ["hit", "miss"])
        assert marker.read_bytes() == b"keep"
        print("unrelated file preserved")
    finally:
        for lang in BROKEN:
            request_watch_stop(base / lang)
            assert wait_for_watch_to_stop(base / lang)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
