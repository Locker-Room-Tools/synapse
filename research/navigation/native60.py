"""Replay offline activation, shared edits and rollback with the cycle 57 wheel."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp import ClientSession

from research.navigation import native23, native51
from research.navigation.host60 import activate, inventory, selected
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

ENTRY = Path(__file__).with_name("host60.py").resolve()


def launches(trace: Path, slot: Path, rust: bool, *, fixed: bool = False) -> None:
    records = {tuple(json.loads(line)) for line in trace.read_text().splitlines()}
    if rust:
        analyzer = str(slot / ("bin/rust-analyzer" if fixed else "rust-analyzer"))
        assert records == {
            ("scip", analyzer),
            ("decoder", str(slot / "scip")),
            ("lsp", analyzer),
        }, records
    else:
        package = slot / ("typescript/node_modules/typescript" if fixed else "typescript")
        assert records == {
            ("typescript", str(slot / "typescript/calls.cjs"), str(package / "lib/typescript.js"))
        }, records
    trace.write_text("")


def fixture(root: Path, rust: bool) -> tuple[Path, str, str, int, str]:
    if rust:
        native23.setup(root)
        source = root / native23.CLIENT
        os.environ["CARGO_TARGET_DIR"] = str(root / "target")
        caller, target, line, provider = "run", "choose", 1, "rust-analyzer"
    else:
        root.mkdir()
        (root / "tsconfig.json").write_text(json.dumps(native51.CONFIG))
        for name, body in native51.FILES.items():
            (root / name).write_text(body)
        source = root / "render.tsx"
        caller, target, line, provider = "render", "blue", 7, "TypeScript"
    return source, caller, target, line, provider


async def verify_path(
    client: ClientSession, keys: list[str], line: int, provider: str, text: str
) -> str:
    await native51.visible(client, keys[0], text)
    generation = await route(client, keys, [line], provider)
    result = json.loads(await call(client, None, symbols=keys, mode="path", focus="source"))
    assert result["coverage"]["generation"] == generation and text in json.dumps(result["src"]), (
        result
    )
    return generation


async def exercise(cache: Path, base: Path, rust: bool) -> None:
    python = cache / "cycle57/venv/bin/python"
    root, store = base / "repo", base / "store"
    first, second = store / "v1", store / "v2"
    first.mkdir(parents=True)
    marker = store / "unrelated"
    marker.write_text("keep")
    shutil.copy(cache / "cycle09/bin/rust-analyzer", first)
    shutil.copytree(cache / "cycle09/batch/node_modules", first / "scip/node_modules")
    shutil.copytree(cache / "cycle31/tools/node_modules/typescript", first / "typescript")
    shutil.copy("backends/typescript/calls.cjs", first / "typescript")
    expected = inventory(first)
    assert activate(first, expected)
    source, caller, target, line, provider = fixture(root, rust)
    original = source.read_text()
    os.environ.update(SYNAPSE_DATA_DIR=str(base / "data"), REPLAY_STORE=str(store))
    logs = [base / name for name in ("old", "new", "rollback")]

    async def verify(client: ClientSession, index: int, text: str) -> str:
        generation = await verify_path(client, keys, line, provider, text)
        slot = second if index == 1 else first
        launches(logs[index], slot, rust)
        print(provider, logs[index].name, slot.name, generation, text)
        return generation

    try:
        os.environ["REPLAY_LOG"] = str(logs[0])
        async with session(python, root, None, False, entry=ENTRY) as plain:
            ids = orient_handles(await call(plain, None, terms=[caller, target]))
            keys = [
                next(h for (name, _, _), h in ids.items() if name == n) for n in (caller, target)
            ]
            text = target + "()"
            await native51.visible(plain, keys[0], text)
            assert not logs[0].exists()
            async with session(python, root, root, True, entry=ENTRY) as old:
                before = await verify(old, 0, text)
                second.mkdir()
                shutil.copy(first / "rust-analyzer", second)
                assert not activate(second, expected) and selected(store) == first
                shutil.copytree(first, second, dirs_exist_ok=True)
                metadata = second / "typescript/package.json"
                metadata.write_text('{"name":"typescript","version":"0.0.0"}')
                assert not activate(second, expected) and selected(store) == first
                assert await route(old, keys, [line], provider) == before
                await native51.visible(plain, keys[0], text)
                print(provider, "interrupted and incompatible rejected")
                shutil.copy(first / "typescript/package.json", metadata)
                assert activate(second, expected) and selected(store) == second
                os.environ["REPLAY_LOG"] = str(logs[1])
                async with session(python, root, root, True, entry=ENTRY) as new:
                    initial = await verify(new, 1, text)
                    changed = text + " + 1"
                    save(source, original.replace(text, changed))
                    await native51.visible(plain, keys[0], changed)
                    a, b = await asyncio.gather(verify(old, 0, changed), verify(new, 1, changed))
                    assert a != before and b != initial
                    assert activate(first, expected) and selected(store) == first
                    os.environ["REPLAY_LOG"] = str(logs[2])
                    async with session(python, root, root, True, entry=ENTRY) as restored:
                        c = await verify(restored, 2, changed)
                        latest = text + " + 2"
                        save(source, original.replace(text, latest))
                        await native51.visible(plain, keys[0], latest)
                        after = await asyncio.gather(
                            verify(old, 0, latest),
                            verify(new, 1, latest),
                            verify(restored, 2, latest),
                        )
                        assert all(x != y for x, y in zip(after, (a, b, c), strict=True))
            assert inventory(first) == inventory(second) == expected
            save(store / "active", "../repo")
            invalid = base / "invalid"
            os.environ["REPLAY_LOG"] = str(invalid)
            async with session(python, root, root, False, entry=ENTRY) as fallback:
                await native51.visible(fallback, keys[0], latest)
                assert not invalid.exists()
            assert marker.read_text() == "keep"
            print(provider, "rollback and structural fallback OK", len(expected), "files per set")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for language in ("typescript", "rust"):
            with patch.dict(os.environ):
                asyncio.run(
                    exercise(
                        Path(sys.argv[1]).resolve(),
                        Path(tmp).resolve() / language,
                        language == "rust",
                    )
                )
