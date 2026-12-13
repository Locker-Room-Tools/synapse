import asyncio
import json
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from research.benchmarks import trial56 as t


def test_private_transcripts_and_blind_join(tmp_path: Path) -> None:
    jobs = []
    for arm in t.ARMS:
        for task in t.QUESTIONS:
            log = tmp_path / f"{arm}-{task}"
            root = tmp_path / f"case-{arm}-{task}" / "workspace"
            for folder in (root, tmp_path / "frozen"):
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
    assert len(packets) == 14
    for p in packets:
        assert set(p) <= {"id", "question", "answer", "diff"}
        assert "secret" not in json.dumps(p)
        if p["question"] == t.QUESTIONS["py_list"]:
            assert "+after" in p["diff"]
    scores = [{"id": p["id"], "score": i % 4} for i, p in enumerate(reversed(packets))]
    path = tmp_path / "scores.jsonl"
    t.save(path, scores)
    records = t.join(tmp_path)
    assert len(records) == 16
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
    invalid_results: list[t.Row] = [dict(subtype="unknown"), dict(is_error=False), dict(usage=None)]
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


async def probe(server: t.Row, root: Path) -> None:
    params = StdioServerParameters(**server, cwd=root)
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        assert {tool.name for tool in (await client.list_tools()).tools} == {
            "synapse_orient",
            "synapse_inspect",
        }
        denied = await client.call_tool("synapse_orient", {"workspace_path": ".."})
        assert denied.isError
        hit = await client.call_tool("synapse_orient", {"terms": ["write_entry"]})
        assert not hit.isError and hasattr(hit.content[0], "text")
        handle = json.loads(hit.content[0].text)["matches"][0]["h"]
        seen = await client.call_tool("synapse_inspect", {"symbols": [handle]})
        assert not seen.isError and hasattr(seen.content[0], "text")
        assert "def write_entry" in seen.content[0].text


@pytest.mark.slow
def test_offline_matrix(tmp_path: Path) -> None:
    batch = tmp_path / "batch"
    t.prepare(batch, "stub", 1)
    jobs = t.load(batch / "plan.jsonl")
    assert len({j["cwd"] for j in jobs}) == 16
    for job in jobs:
        args = job["argv"]
        assert "--restricted" in args and "--strict-mcp-config" in args and "--bare" in args
        servers = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]
        root = Path(job["cwd"])
        if job["arm"] == "none":
            assert not servers and "mcp__" not in args[args.index("--allowedTools") + 1]
        elif job["task"] == "py_legacy":
            asyncio.run(probe(servers["synapse"], root))
            (state,) = (root.parent / "data").rglob("watch.json")
            assert json.loads(state.read_bytes())["running"] is False
