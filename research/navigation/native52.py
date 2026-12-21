"""Replay fixed captured projects with fresh programs and one Language Service."""

import json
import shutil
import subprocess
import sys
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from typing import Any

from research.navigation.native31 import codec
from research.navigation.native51 import CONFIG, FILES, VIEW
from synapse.core.watch.project import _inputs

type Sources = dict[str, str]
type Frame = tuple[str, Sources, str]
CLIENT = """import { pick } from "./choice"
export function invoke() { return pick() }
export function indirect(work: () => number) { return work() }
"""
BLUE = 'export { blue as pick } from "../leaf"'
GREEN = BLUE.replace("blue", "green")
INDEX = "choice/index.ts"
NEAR = "choice.ts"


def frames() -> list[Frame]:
    start = FILES | {
        "tsconfig.json": json.dumps(CONFIG | {"files": [*FILES, "client.ts"]}),
        "client.ts": CLIENT,
        INDEX: BLUE,
        "choice/package.json": '{"types":"./index.ts"}',
        "choice/alt.ts": GREEN,
        "choice.preferred.ts": GREEN.replace("../", "./"),
    }
    redirect = start | {INDEX: GREEN}
    nearer = redirect | {NEAR: BLUE.replace("../", "./")}
    missing = {name: text for name, text in redirect.items() if name != INDEX}
    config = json.loads(start["tsconfig.json"])
    config["compilerOptions"]["moduleSuffixes"] = [".preferred", ""]
    return [
        ("initial", start, "blue"),
        ("jsx-green", start | {"render.tsx": VIEW.replace("blue()", "green()")}, "blue"),
        ("jsx-error", start | {"render.tsx": VIEW.replace("blue()", "missing()")}, "2304"),
        ("jsx-repair", start, "blue"),
        ("re-export", redirect, "green"),
        ("add-nearer", nearer, "blue"),
        ("remove-nearer", redirect, "green"),
        ("missing-module", missing, "2307"),
        ("restore-module", start, "blue"),
        ("config", start | {"tsconfig.json": json.dumps(config)}, "green"),
        ("restore-config", start, "blue"),
        ("package", start | {"choice/package.json": '{"types":"./alt.ts"}'}, "green"),
        ("restore-package", start, "blue"),
    ]


def run(root: Path, compiler: Path, mode: str, cases: list[Frame]) -> dict[str, Any]:
    payload = json.dumps(dict(root=str(root), frames=[sources for _, sources, _ in cases]))
    raw = subprocess.check_output(
        ["node", "--expose-gc", Path(__file__).with_name("service52.cjs"), compiler, mode],
        input=payload,
        text=True,
        timeout=180,
    )
    result: dict[str, Any] = json.loads(raw)
    return result


def codec_frames(cache: Path, root: Path) -> list[Frame]:
    modules = cache / "cycle31/tools/node_modules"
    node = shutil.which("node")
    assert node
    codec(root, modules / "@jridgewell/sourcemap-codec", modules / "typescript", Path(node))
    sources = {k: v.decode() for k, v in _inputs(root, "tsconfig.json").items()}
    file = "src/vlq.ts"
    shifted = sources | {file: "// 🧭\n" + sources[file]}
    invalid = shifted | {file: shifted[file] + "\nconst bad: number = 'text';\n"}
    return [
        ("codec", sources, "encodeInteger"),
        ("shift", shifted, "encodeInteger"),
        ("type-error", invalid, "2322"),
        ("repair", sources, "encodeInteger"),
    ]


def verify(frame: Frame, evidence: dict[str, Any]) -> None:
    name, sources, expected = frame
    calls = evidence["calls"]
    if expected.isdigit():
        assert evidence["error"] and calls is None
        assert [d[4] for d in evidence["issues"]] == [int(expected)], name
        return
    assert evidence["error"] is None and not evidence["issues"], name
    edges = [(c["owner"]["text"], c["target"]["text"]) for c in calls if "owner" in c]
    if expected == "encodeInteger":
        assert ("_encodeOriginalScopes", expected) in edges
        return
    assert sources["client.ts"] == CLIENT
    assert sorted(edges) == [
        ("entry", "view"),
        ("invoke", expected),
        ("render", "green" if name == "jsx-green" else "blue"),
        ("view", "render"),
    ], (name, edges)
    assert len(calls) == 8
    assert sorted(c["site"]["text"] for c in calls if "owner" not in c) == ["Error"] * 3 + ["work"]


def compare(compiler: Path, root: Path, cases: list[Frame], failures: set[str]) -> None:
    reference: list[dict[str, Any]] = []
    for mode in ("fresh", "versions", "invalidate"):
        first: list[float] = []
        warm: list[float] = []
        heap: list[float] = []
        rss: list[float] = []
        for trial in range(3):
            data = run(root, compiler, mode, cases)
            rows = data["results"]
            first.append(rows[0]["ms"])
            warm.extend(r["ms"] for r in rows[1:])
            heap.append((data["retained"]["heapUsed"] - data["baseline"]["heapUsed"]) / 2**20)
            rss.append(data["retained"]["rss"] / 2**20)
            different = set()
            for i, (frame, row) in enumerate(zip(cases, rows, strict=True)):
                label = frame[0]
                ev = row["evidence"]
                if mode == "fresh" and trial == 0:
                    verify(frame, ev)
                    reference.append(ev)
                    calls = ev["calls"] or []
                    print(
                        label,
                        "bound",
                        sum("target" in c for c in calls),
                        "sites",
                        len(calls),
                        "errors",
                        [d[4] for d in ev["issues"]],
                    )
                if ev != reference[i]:
                    different.add(label)
                    delta = [k for k in ev if ev[k] != reference[i][k]]
                    print(
                        mode,
                        label,
                        delta,
                        [
                            c["target"]["text"]
                            for c in ev["calls"] or []
                            if c.get("owner", {}).get("text") == "invoke"
                        ],
                        [d[4] for d in ev["issues"]],
                    )
            assert different == (failures if mode == "versions" else set()), different
            print(root.name, mode, trial + 1, "ms", [round(r["ms"], 1) for r in rows])
        p95 = sorted(warm)[ceil(0.95 * len(warm)) - 1]
        print(
            root.name,
            mode,
            "median first / warm / warm p95 ms / retained heap delta / RSS MiB",
            *(round(v, 1) for v in (median(first), median(warm), p95, median(heap), median(rss))),
        )
    for frame, expected in zip(cases, reference, strict=True):
        if frame[0] in failures:
            restarted = run(root, compiler, "versions", [frame])
            assert restarted["results"][0]["evidence"] == expected
            print("restart restored", frame[0])


def main(cache: Path, base: Path) -> None:
    compiler = cache / "cycle31/tools/node_modules/typescript/lib/typescript.js"
    root = base / "mixed"
    root.mkdir()
    (root / NEAR).write_text('throw Error("disk")')
    compare(compiler, root, frames(), {"add-nearer", "restore-module", "package"})
    real = base / "codec"
    compare(compiler, real, codec_frames(cache, real), set())


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        main(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
