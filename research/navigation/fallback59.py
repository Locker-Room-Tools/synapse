"""Price path-miss replies and independently check physical compiler line coverage."""

import argparse
import json
from collections.abc import Iterator
from importlib import import_module
from pathlib import Path
from typing import Any

type Reply = dict[str, Any]
type Location = tuple[str, int]


def encode(reply: Reply) -> str:
    return json.dumps(reply, ensure_ascii=False, separators=(",", ":"))


def project(full: Reply, hint: Reply | None, arm: str) -> Reply:
    """Replace redundant navigation metadata while keeping site labels verbatim."""
    start, end = full["symbols"]
    both = arm in ("balanced", "sources")
    keep = ("h", "n", "f", "lines", "sig")
    incoming = ("callers", "refs_in", "hypotheses", "hyp_total", "in_total", "in_omitted")
    outgoing = ("callees", "refs_out", "out_total", "out_omitted")
    left = {
        k: v for k, v in start.items() if k in (*keep, "src", *outgoing) or (both and k in incoming)
    }
    right = {
        k: v
        for k, v in end.items()
        if k in (*keep, *incoming) or (both and k in outgoing) or (arm == "sources" and k == "src")
    }
    out = {k: full[k] for k in ("files", "group_fields", "site_fields")}
    scope = {
        "directed": "start-source-outgoing-and-end-incoming",
        "balanced": "start-source-both-one-hop",
        "sources": "both-sources-both-one-hop",
    }[arm]
    out.update(
        status="not-found",
        symbols=[left, right],
        coverage=dict(
            scope=scope,
            exhaustive=False,
            extraction=full["coverage"]["extraction"],
            original_complete=full["payload_complete"],
        ),
    )
    if hint:
        src = left.get("src")
        if not (
            src
            and full["files"][left["f"]] == hint["file"]
            and src["lines"][0] <= hint["line"] <= src["lines"][1]
        ):
            out["hint"] = hint
    if len(encode(out)) > 9600:
        out.pop("hint", None)
        if len(encode(out)) > 9600:
            return full
    return out


def locations(reply: Reply) -> tuple[set[Location], set[Location]]:
    """Read physical coordinates only. A matching line cannot prove a binding."""
    text: set[Location] = set()
    pointers: set[Location] = set()
    hint = reply.get("hint", reply if "first" in reply else None)
    if hint:
        text.update((hint["file"], hint["first"] + i) for i in range(len(hint["text"].split("\n"))))
    for symbol in reply.get("symbols", []):
        files = reply["files"]
        if src := symbol.get("src"):
            text.update(
                (files[symbol["f"]], line) for line in range(src["lines"][0], src["lines"][1] + 1)
            )
        sites = list(symbol.get("hypotheses", []))
        for kind in ("callers", "callees", "refs_in", "refs_out"):
            for group in symbol.get(kind, []):
                sites.extend(group[4])
        pointers.update((files[site[0]], site[1]) for site in sites)
    return text, pointers


def evidence(paths: list[list[set[Location]]], reply: Reply) -> dict[str, int]:
    text, sites = locations(reply)
    seen = text | sites
    useful = set().union(*(hop for path in paths for hop in path))
    return dict(
        lines=len(seen & useful),
        source=len(text & useful),
        first=int(any(path[0] & seen for path in paths)),
        route=int(any(all(hop & seen for hop in path) for path in paths)),
    )


def score(records: Iterator[Reply]) -> Iterator[Reply]:
    tokenize = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    for record in records:
        full = json.loads(record["full"])
        assert [s["h"] for s in full["symbols"]] == record["handles"]
        assert encode(full) == record["full"]
        hint = json.loads(record["hint"]) if record["hint"] else None
        views = {k: project(full, hint, k) for k in ("directed", "balanced", "sources")}
        views["plain"] = project(full, None, "balanced")
        views["both_plain"] = project(full, None, "sources")
        paths = [[{(p, n) for p, n in hop} for hop in path] for path in record["routes"]]
        result = {}
        for arm, reply in (("full", full), ("site", hint), *views.items()):
            if reply:
                if arm in ("balanced", "sources", "plain", "both_plain"):
                    old_text, old_sites = locations(full)
                    new_text, new_sites = locations(reply)
                    assert old_sites == new_sites
                    if arm in ("sources", "both_plain"):
                        assert old_text <= new_text
                result[arm] = dict(tokens=len(tokenize(encode(reply))), **evidence(paths, reply))
        yield dict(
            pair=record["pair"],
            project=record["project"],
            hint_added="hint" in views["balanced"],
            **result,
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("fixtures", type=Path, nargs="+")
    for path in cli.parse_args().fixtures:
        with path.open() as stream:
            for row in score(map(json.loads, stream)):
                print(encode(row))
