"""Price scoped orientation alternatives on frozen compiler tasks."""

import json
from collections import defaultdict
from collections.abc import Iterator
from functools import cache
from importlib import import_module
from pathlib import Path
from typing import Any

from research.navigation.flows52 import Graph, Node, tasks, verified
from research.navigation.leads56 import Evidence
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace

type Selector = tuple[str, str]
type Entry = tuple[str, int, str] | tuple[str, int, str, str]


def exact_page(entries: dict[Selector, list[Entry]], selectors: tuple[Selector, ...]) -> str:
    """Share one bounded reply across exact file/name groups in round-robin order."""
    if not selectors:
        raise ValueError("Missing selector")
    groups: list[dict[str, Any]] = [
        dict(file=path, name=name, total=len(entries.get((path, name), [])), rows=[])
        for path, name in selectors
    ]
    scoped = bool(selectors[0][0])
    fields = ["h", "line", "owner"]
    if not scoped:
        fields.append("file")
    payload = dict(
        scope="indexed-file-exact-name" if scoped else "indexed-exact-name",
        fields=fields,
        groups=groups,
    )

    def render() -> str:
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    size = len(render())
    if size > 3200:
        raise ValueError("Selectors exceed response budget")
    for pos in range(max(int(g["total"]) for g in groups)):
        for key, group in zip(selectors, groups, strict=True):
            if pos >= int(group["total"]):
                continue
            entry = entries[key][pos]
            size += len(json.dumps(entry, ensure_ascii=False, separators=(",", ":"))) + (pos > 0)
            if size > 3200:
                return render()
            group["rows"].append(entry)
    return render()


def redundant_scope(reply: dict[str, Any]) -> set[Selector]:
    """A file alone cannot distinguish homonyms already clustered in that file."""
    paths: dict[str, list[str]] = defaultdict(list)
    for item in [*reply["matches"], *reply.get("weak", [])]:
        paths[item["n"]].append(reply["files"][item["f"]])
    return {
        (files[0], name) for name, files in paths.items() if len(files) > 1 and len(set(files)) == 1
    }


def compare(
    root: Path,
    index: SymbolIndex,
    evidence: Evidence,
    graph: Graph,
    keys: dict[Node, str],
    trace: dict[str, Any],
) -> Iterator[dict[str, Any]]:
    encode = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    ids = {evidence.nodes[k]["handle"]: n for n, k in keys.items()}
    entries: dict[Selector, list[Entry]] = defaultdict(list)
    for row in evidence.nodes.values():
        if row["kind"] == "import":
            continue
        owner = evidence.nodes.get(row["container_id"])
        item = (row["handle"], row["start_line"], owner["name"][:48] if owner else "")
        entries[row["file_path"], row["name"]].append(item)
        entries["", row["name"]].append((*item, row["file_path"]))
    for values in entries.values():
        values.sort(key=lambda e: (e[1], e[0]))

    @cache
    def normal(
        terms: tuple[str, ...], scope: str | None
    ) -> tuple[set[str], set[str], int, set[Selector]]:
        raw = orient_workspace(index, OrientRequest(terms, path_scope=scope), workspace_root=root)
        data = json.loads(raw)
        return (
            {m["h"] for m in data["matches"]},
            {m["h"] for m in data.get("weak", [])},
            len(encode(raw)),
            redundant_scope(data),
        )

    @cache
    def packed(selectors: tuple[Selector, ...]) -> tuple[set[str], int]:
        raw = exact_page(entries, tuple(dict.fromkeys(selectors)))
        assert len(raw) <= 3200
        return {r[0] for g in json.loads(raw)["groups"] for r in g["rows"]}, len(encode(raw))

    for pair, row in zip(tasks(graph, None), trace["rows"], strict=True):
        if tuple(map(tuple, row["pair"])) != pair or sum(row["parts"]) != row["tokens"]:
            raise ValueError("Trace mismatch")
        if not row["calls"]:
            assert any(n not in keys for n in pair)
            continue
        symbols = [evidence.nodes[keys[n]] for n in pair]
        selectors = tuple((s["file_path"], s["name"]) for s in symbols)
        handles = tuple(s["handle"] for s in symbols)
        initial, weak, first, clustered = normal(tuple(s["name"] for s in symbols), None)
        status = row["status"]
        tail = {"missing": 0, "not-found": 2, "found": 1, "unverified": 1}[status]
        baseline = row["parts"][: row["calls"] - tail]
        downstream = row["parts"][len(baseline) :]
        if status == "missing":
            raw = inspect_symbols(index, InspectRequest(handles, mode="path"), workspace_root=root)
            downstream = [len(encode(raw))]
            reply = json.loads(raw)
            status = reply["status"]
            if status == "found":
                if not verified(reply, graph, ids, pair):
                    status = "unverified"
            else:
                downstream.append(
                    len(
                        encode(inspect_symbols(index, InspectRequest(handles), workspace_root=root))
                    )
                )
        results = {}
        for arm in (
            "original",
            "first",
            "weak",
            "clustered",
            "compact",
            "files",
            "names",
            "names_scoped",
        ):
            shown = initial.copy()
            costs = [first]
            if arm == "files":
                shown, costs[0] = packed(selectors)
            if arm in ("names", "names_scoped"):
                candidates, costs[0] = packed(tuple(("", name) for _, name in selectors))
                shown = candidates.copy()
            if arm not in ("first", "files", "names"):
                if arm in ("weak", "clustered"):
                    shown.update(weak)
                for selector, handle in zip(selectors, handles, strict=True):
                    if handle in shown or (arm == "clustered" and selector in clustered):
                        continue
                    if arm in ("compact", "names_scoped"):
                        extra, cost = packed((selector,))
                    else:
                        extra, secondary, cost, _ = normal((selector[1],), selector[0])
                        if arm in ("weak", "clustered"):
                            extra = extra | secondary
                    shown.update(extra)
                    costs.append(cost)
            visible = shown.issuperset(handles)
            if arm == "original":
                assert costs == baseline and visible == (row["status"] != "missing")
            results[arm] = dict(
                calls=len(costs) + (len(downstream) if visible else 0),
                orient=sum(costs),
                retries=len(costs) - 1,
                retry_tokens=sum(costs[1:]),
                status=status if visible else "missing",
                tokens=sum(costs) + (sum(downstream) if visible else 0),
            )
        yield dict(project=root.name, pair=pair, arms=results)
