import asyncio
import json
import os
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from research.benchmarks import trial56 as t
from research.benchmarks import trial57


@pytest.mark.parametrize("expanded", [False, True])
def test_private_transcripts_and_blind_join(tmp_path: Path, expanded: bool) -> None:
    if expanded:
        (tmp_path / "external").mkdir()
    size = 32 if expanded else 16
    jobs = []
    for arm in t.ARMS:
        for task in t.questions(tmp_path):
            log = tmp_path / f"{arm}-{task}"
            root = tmp_path / f"case-{arm}-{task}" / "workspace"
            for folder in (root, t.frozen_tree(tmp_path, task)):
                (folder / t.EDIT).parent.mkdir(parents=True, exist_ok=True)
                (folder / t.EDIT).write_text(
                    "after\n" if task == "py_list" and folder == root else "before\n"
                )
            jobs.append(dict(arm=arm, task=task, model="stub", cwd=str(root), log=str(log)))
            tools = ["Read", "Grep", "Glob"] + (["Edit"] if task == "py_list" else [])
            init = dict(
                type="system",
                subtype="init",
                model="stub",
                tools=tools + (sorted(t.MCP) if arm != "none" else []),
            )
            msg = dict(
                type="assistant",
                message={"id": "secret", "content": [{"type": "tool_use", "name": "Read"}]},
            )
            result = dict(
                type="result",
                subtype="success",
                is_error=False,
                result="OK",
                modelUsage={"stub": {}},
                duration_ms=42,
                usage=dict(
                    input_tokens=3,
                    cache_read_input_tokens=4,
                    cache_creation_input_tokens=5,
                    output_tokens=6,
                ),
            )
            if arm == "rc3" and task in {"py_owner", "py_list"}:
                result.update(
                    subtype="error_max_budget_usd"
                    if task == "py_list"
                    else "error_during_execution",
                    is_error=True,
                    result="secret diagnostics",
                    errors=["secret"],
                )
            t.save(log, [init, msg, msg, result])
    t.save(tmp_path / "plan.jsonl", jobs)
    t.blind(tmp_path)
    packets = t.load(tmp_path / "judge.jsonl")
    assert len(packets) == size - 2
    for p in packets:
        assert set(p) <= {"id", "question", "answer", "diff"}
        assert "secret" not in json.dumps(p)
        if p["question"] == t.QUESTIONS["py_list"]:
            assert "+after" in p["diff"]
    scores = [{"id": p["id"], "score": i % 4} for i, p in enumerate(reversed(packets))]
    path = tmp_path / "scores.jsonl"
    t.save(path, scores)
    records = t.join(tmp_path)
    assert len(records) == size
    failed = [r for r in records if r["status"] != "success"]
    assert len(failed) == 2 and all(r["accuracy"] == 0 for r in failed)
    assert "secret" not in json.dumps(records)
    assert {r["id"]: r["accuracy"] for r in records if r["status"] == "success"} == {
        s["id"]: s["score"] for s in scores
    }
    assert all(r["total_tokens"] == 18 and r["requests"] == 1 and r["calls"] == 2 for r in records)
    for invalid in [
        scores + [{"id": failed[0]["id"], "score": 1}],
        scores[:-1],
        scores[:-1] + scores[:1],
        scores[:-1] + [dict(scores[-1], score=True)],
    ]:
        path.unlink()
        t.save(path, invalid)
        with pytest.raises(ValueError):
            t.join(tmp_path)
    with pytest.raises(ValueError, match="profile"):
        t.capture(dict(jobs[0], arm="rc2"))

    log = Path(jobs[-1]["log"])
    events = t.load(log)
    invalid_results: list[t.Row] = [
        dict(subtype="unknown"),
        dict(is_error=not events[-1]["is_error"]),
        dict(usage=None),
    ]
    for bad in invalid_results:
        log.unlink()
        t.save(log, [*events[:-1], dict(events[-1], **bad)])
        with pytest.raises((TypeError, ValueError)):
            t.capture(jobs[-1])


def test_reject_out_of_scope_workspace_changes(tmp_path: Path) -> None:
    root = tmp_path / "case" / "workspace"
    for folder in (root, tmp_path / "frozen"):
        (folder / t.EDIT).parent.mkdir(parents=True)
        (folder / t.EDIT).write_text("before")
        (folder / "other.py").write_text("constant")
    extra = root / "added.py"
    extra.touch()
    with pytest.raises(ValueError):
        t.verified_diff(root, "py_list")
    extra.unlink()
    other = root / "other.py"
    other.unlink()
    with pytest.raises(ValueError):
        t.verified_diff(root, "py_list")
    other.write_text("changed")
    with pytest.raises(ValueError):
        t.verified_diff(root, "py_list")
    other.write_text("constant")
    (root / t.EDIT).write_text("changed")
    with pytest.raises(ValueError):
        t.verified_diff(root, "py_owner")
    (root / t.EDIT).unlink()
    (root / t.EDIT).symlink_to(other)
    with pytest.raises(ValueError, match="Symlink"):
        t.verified_diff(root, "py_list")


async def probe(server: t.Row, root: Path, name: str, source: str) -> None:
    params = StdioServerParameters(**server, cwd=root)
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        assert {tool.name for tool in (await client.list_tools()).tools} == {
            "synapse_orient",
            "synapse_inspect",
        }
        denied = await client.call_tool("synapse_orient", {"workspace_path": ".."})
        assert denied.isError
        hit = await client.call_tool("synapse_orient", {"terms": [name]})
        assert not hit.isError and hasattr(hit.content[0], "text")
        handle = json.loads(hit.content[0].text)["matches"][0]["h"]
        seen = await client.call_tool("synapse_inspect", {"symbols": [handle]})
        assert not seen.isError and hasattr(seen.content[0], "text")
        assert source in seen.content[0].text


@pytest.mark.slow
@pytest.mark.parametrize("expanded", [False, True])
def test_offline_matrix(tmp_path: Path, expanded: bool) -> None:
    if expanded and not os.getenv("TRIAL57_INPUTS"):
        pytest.skip("Set TRIAL57_INPUTS to the four pinned source directories")
    inputs = Path(os.environ["TRIAL57_INPUTS"]) if expanded else None
    probes = {
        "py_legacy": ("write_entry", "def write_entry"),
        "go_group": ("ValidateFlagGroups", "ValidateFlagGroups() error"),
        "rs_slice": ("decode_helper", "fn decode_helper("),
        "ts_cancel": ("createCancelablePromise", "function createCancelablePromise"),
        "cs_timeout": ("SetupCommand", "IDbCommand SetupCommand"),
    }
    batch = tmp_path / "batch"
    t.prepare(batch, "stub", 1, inputs)
    jobs = t.load(batch / "plan.jsonl")
    assert len({j["cwd"] for j in jobs}) == (32 if expanded else 16)
    for job in jobs:
        args = job["argv"]
        assert "--restricted" in args and "--strict-mcp-config" in args and "--bare" in args
        servers = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]
        root = Path(job["cwd"])
        if job["arm"] == "none":
            assert not servers and "mcp__" not in args[args.index("--allowedTools") + 1]
        elif job["task"] in probes:
            asyncio.run(probe(servers["synapse"], root, *probes[job["task"]]))
            assert not t.verified_diff(root, job["task"])
            (state,) = (root.parent / "data").rglob("watch.json")
            assert json.loads(state.read_bytes())["running"] is False


def test_reject_changed_or_linked_source(tmp_path: Path) -> None:
    assert trial57.QUESTIONS.keys() == trial57.SOURCES.keys()
    source = tmp_path / "vscode/src/vs/base/common/bad.ts"
    source.parent.mkdir(parents=True)
    source.write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        trial57.freeze(tmp_path, tmp_path / "out")
    source.unlink()
    source.symlink_to(__file__)
    with pytest.raises(ValueError, match="regular"):
        trial57.freeze(tmp_path, tmp_path / "other")
