"""Blinded whole-workflow comparison with two isolated MCP implementations."""

import json
import os
import subprocess
import sys
from contextlib import ExitStack
from functools import cache
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from unittest.mock import patch

from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import Row, Trial, blind, join, record

TASKS = (
    (
        "nodatime-3.2.2",
        "FromDateTimeOffset PlusTicks ZonedDateTime.cs Instant.cs",
        "Start with a path search from ZonedDateTime.FromDateTimeOffset to Instant.PlusTicks. "
        "Even on a miss trace the route. Cite each call in order. How are the input ticks "
        "adjusted, and what zone does the outer method construct?",
        (("src/NodaTime/ZonedDateTime.cs", 609), ("src/NodaTime/Instant.cs", 591)),
    ),
    (
        "pflag@v1.0.10",
        "newStringSliceValue StringSliceVar string_slice.go FlagSet",
        "A change to newStringSliceValue could affect two FlagSet methods registering a "
        "caller-supplied slice pointer. Cite their calls in order without then with shorthand. "
        "What shorthand does each pass, and what does the helper do to the pointed-to value?",
        (("string_slice.go", 105), ("string_slice.go", 110)),
    ),
    (
        "click",
        "format_help Command core.py format_usage",
        "In Command.format_help identify the last formatting step. Cite its invocation and "
        "the sibling method's declaration. When does that method emit output, and how is "
        "the text cleaned and laid out?",
        (("core.py", 1181), ("core.py", 1212)),
    ),
    (
        "serilog-4.2.0",
        "Render VisitUnsupportedValue PropertiesOutputFormat.cs LogEventPropertyValueVisitor.cs",
        "Audit only the path search from PropertiesOutputFormat.Render to "
        "LogEventPropertyValueVisitor.VisitUnsupportedValue. State the status, allowed "
        "resolutions, visited count, limits hit and whether this excludes a path. Use empty sites.",
        (),
    ),
    (
        "base64-0.22.1",
        "encode_slice encoded_len encode.rs engine/mod.rs",
        "Trace Engine::encode_slice into encoded_len. Cite the size call then the checked "
        "multiplication. For five bytes how large is the result with and without padding? "
        "What does encode_slice return if the output buffer is too short?",
        (("src/engine/mod.rs", 207), ("src/encode.rs", 104)),
    ),
    (
        "serilog-4.2.0",
        "RenderValue VisitDictionaryValue MessageTemplateRenderer.cs "
        "LogEventPropertyValueVisitor.cs",
        "Start with a path search from MessageTemplateRenderer.RenderValue to "
        "LogEventPropertyValueVisitor.VisitDictionaryValue. Even on a miss trace the calls "
        "and cite each hop. For a dictionary, when is the JSON branch taken, and how is "
        "the dictionary visitor selected?",
        (
            ("src/Serilog/Rendering/MessageTemplateRenderer.cs", 100),
            ("src/Serilog/Formatting/Json/JsonValueFormatter.cs", 48),
            ("src/Serilog/Data/LogEventPropertyValueVisitor.cs", 59),
        ),
    ),
    (
        "uuid@v1.6.0",
        "NewRandom NewString version4.go Must",
        "Assess a change to NewRandom for New and NewString. Cite the two calls in that "
        "order. How is an error handled and what does each wrapper return on success?",
        (("version4.go", 14), ("version4.go", 22)),
    ),
    (
        "httpx",
        "iter_lines Response _models.py iter_bytes",
        "Find the sibling method that Response.iter_lines uses for text iteration. Cite "
        "its declaration and its call to iter_bytes. Which encoding is used if none is "
        "available and what does iter_lines flush at the end?",
        (("_models.py", 907), ("_models.py", 916)),
    ),
    (
        "nodatime-3.2.2",
        "ForSystemDefault FromTimeSpan BclDateTimeZone.cs Offset.cs",
        "Audit only the path search from BclDateTimeZone.ForSystemDefault to Offset.FromTimeSpan. "
        "Report status, visited count, limits hit, maximum hops and whether the search "
        "excludes a route. Use empty sites.",
        (),
    ),
    (
        "dotenv",
        "resolve_variables DotEnv dict main.py",
        "Trace DotEnv.dict into resolve_variables. Cite the resolution call and the line "
        "joining resolved atoms. What enables this branch? Which source wins a name "
        "collision for each override setting?",
        (("main.py", 84), ("main.py", 307)),
    ),
)


type Questions = tuple[tuple[str, str, str, tuple[tuple[str, int], ...]], ...]


def prepare(base: Path, roots: dict[str, str], tasks: Questions = TASKS) -> None:
    base.mkdir(mode=0o700)
    for task, (project, terms, question, sites) in enumerate(tasks, 1):
        folder = base / str(task)
        folder.mkdir()
        root = Path(roots[project]).resolve(strict=True)
        for file, line in sites:
            assert (root / file).read_text().splitlines()[line - 1].strip()
        case = dict(
            root=str(root), question=question, terms=terms.split(), paths=[[[s] for s in sites]]
        )
        (folder / "case").write_text(wire(case))


async def serve() -> None:
    from mcp.server.fastmcp import FastMCP
    from mcp.types import CallToolRequest, CallToolRequestParams, CallToolResult, TextContent

    from research.benchmarks.follow60 import request
    from synapse.mcp import tools
    from synapse.mcp.instructions import SERVER_INSTRUCTIONS
    from synapse.mcp.profiles import ToolProfile
    from synapse.mcp.server import register_tools

    expected = Path(os.environ["PYTHONPATH"].split(os.pathsep)[0])
    if not Path(tools.__file__).resolve().is_relative_to(expected):
        raise RuntimeError(f"Expected MCP implementation under {expected}")
    server = FastMCP("trial")
    register_tools(server, ToolProfile.DEFAULT)
    handler = server._mcp_server.request_handlers[CallToolRequest]
    schemas = [
        dict(name=t.name, description=t.description, inputSchema=t.inputSchema)
        for t in await server.list_tools()
    ]
    for line in sys.stdin:
        case, action, args = json.loads(line)
        if action == "setup":
            setup = dict(instructions=SERVER_INSTRUCTIONS, tools=schemas, question=case["question"])
            print(wire([wire(setup), 0, 0]), flush=True)
            continue
        with patch.object(tools, "_navigation_workspace", return_value=Path(case["root"])):
            start = perf_counter_ns()
            cpu = process_time_ns()
            try:
                if action == "read":
                    raw = request(case, "full", action, args)
                else:
                    name = "synapse_inspect" if action == "inspect" else "synapse_orient"
                    if action == "show":
                        params = dict(terms=case["terms"])
                    elif action in ("orient", "inspect") and len(args) == 1:
                        params = json.loads(args[0])
                        if (
                            not isinstance(params, dict)
                            or {"workspace_path", "preview"} & params.keys()
                        ):
                            raise ValueError("Use the assigned workspace without preview")
                    else:
                        raise ValueError("Unknown request")
                    result = (
                        await handler(
                            CallToolRequest(
                                params=CallToolRequestParams(name=name, arguments=params)
                            )
                        )
                    ).root
                    assert isinstance(result, CallToolResult) and isinstance(
                        result.content[0], TextContent
                    )
                    text = result.content[0].text
                    raw = wire(dict(error=text)) if result.isError else text
            except (ValueError, OSError) as exc:
                raw = wire(dict(error=str(exc)))
            duration = process_time_ns() - cpu
            elapsed = perf_counter_ns() - start
        if action == "show":
            raw = wire(
                dict(
                    instructions=SERVER_INSTRUCTIONS,
                    tools=schemas,
                    question=case["question"],
                    terms=case["terms"],
                    evidence=json.loads(raw),
                )
            )
        print(wire([raw, elapsed, duration]), flush=True)


def assign(session: str, task: int) -> str:
    return ("rc4", "candidate")[("abdc".index(session) + task - 1) % 2]


def gateway(stack: ExitStack, timings: list[tuple[int, int]] | None = None) -> Trial:
    @cache
    def worker(arm: str) -> subprocess.Popen[str]:
        src = Path(os.environ["RC4_SRC"] if arm == "rc4" else "src").resolve(strict=True)
        env = dict(os.environ, PYTHONPATH=str(src) + os.pathsep + str(Path.cwd()))
        proc = subprocess.Popen(
            [sys.executable, "-u", "-m", "research.benchmarks.trial68", "serve"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        stack.enter_context(proc)
        return proc

    def reply(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
        proc = worker(arm)
        assert proc.stdin and proc.stdout
        proc.stdin.write(wire([case, action, args]) + "\n")
        proc.stdin.flush()
        raw, elapsed, cpu = json.loads(proc.stdout.readline())
        if timings is not None:
            timings.append((elapsed, cpu))
        return str(raw)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=assign)


def replay(base: Path, trial: Trial, timings: list[tuple[int, int]]) -> None:
    """Warm both servers, then alternate which version leads each task."""
    for run in range(6):
        for task in range(1, trial.count + 1):
            folder = base / str(task)
            case = json.loads((folder / "case").read_text())
            for session in "abcd" if run % 2 else "badc":
                arm = trial.arm(session, task)
                timings.clear()
                for r in load(folder / session)[:-1]:
                    if trial.reply(case, arm, task, r["action"], r["args"]) != r["reply"]:
                        raise ValueError(f"Changed reply {task} {session}")
                if run:
                    print(wire(dict(run=run, task=task, session=session, arm=arm, ns=timings)))


def main() -> None:
    if sys.argv[1:] == ["serve"]:
        import asyncio

        asyncio.run(serve())
        return
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    with ExitStack() as stack:
        timings: list[tuple[int, int]] = []
        trial = gateway(stack, timings)
        if command == "prepare":
            prepare(base, json.loads(Path(params[0]).read_text()))
        elif command == "replay":
            replay(base, trial, timings)
        elif command == "blind":
            blind(base, trial)
        elif command == "join":
            for row in join(base, trial):
                print(wire(row))
        else:
            task, action, *args = params
            print(record(base, command, int(task), action, args, trial))


if __name__ == "__main__":
    main()
