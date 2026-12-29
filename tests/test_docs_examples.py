"""Check fenced documentation examples without invoking their commands or tools."""

import json
import re
import shlex
from argparse import ArgumentParser
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

import anyio
import pytest
from jsonschema import ValidationError, validate  # type: ignore[import-untyped]
from mcp.server.fastmcp import FastMCP
from mcp.types import Tool

from synapse.cli.main import build_parser
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools
from synapse.mcp.workspace import PluginWorkspace

ROOT = Path(__file__).resolve().parents[1]
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*([^\n]*)\n(.*?)^ {0,3}\1[ \t]*$", re.M | re.S)
SHELL_COMMAND = re.compile(r"^(?:[^\n]*\\\n)*[^\n]+", re.M)


def _fences(path: Path) -> Iterator[tuple[str, int, str]]:
    source = path.read_text(encoding="utf-8")
    for fence in FENCE.finditer(source):
        yield fence[2].strip(), source.count("\n", 0, fence.start(3)) + 1, fence[3]


def _check_cli_examples(path: Path, parser: ArgumentParser) -> int:
    count = 0
    for language, first_line, body in _fences(path):
        if language not in {"bash", "console", "sh", "shell"}:
            continue
        for line in SHELL_COMMAND.finditer(body):
            command = line[0].strip().removeprefix("$ ").replace("\\\n", "")
            if not re.search(r"(^|\s)synapse\s", command):
                continue
            argv = shlex.split(command, comments=True)
            while argv and re.match(r"[A-Za-z_]\w*=", argv[0]):
                argv.pop(0)
            if not argv or argv[0] != "synapse":
                continue
            line_number = first_line + body.count("\n", 0, line.start())
            try:
                parser.parse_args(argv[1:])
            except SystemExit as exc:
                assert exc.code == 0, f"{path}:{line_number}: {command}"
            count += 1
    return count


@pytest.fixture(scope="module")
def mcp_tools(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Tool]:
    root = tmp_path_factory.mktemp("trusted-doc-workspace").resolve()
    with pytest.MonkeyPatch.context() as monkeypatch, ExitStack() as lifetime:
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        default, trusted = FastMCP("docs-default"), FastMCP("docs-trusted")
        register_tools(default, ToolProfile.DEFAULT)
        register_tools(trusted, ToolProfile.DEFAULT, workspace=PluginWorkspace(lifetime))
        tools = {tool.name: tool for tool in anyio.run(default.list_tools)}
        tools["synapse_inspect (trusted)"] = next(
            tool for tool in anyio.run(trusted.list_tools) if tool.name == "synapse_inspect"
        )
    return tools


def _check_mcp_examples(path: Path, tools: dict[str, Tool]) -> set[str]:
    checked: set[str] = set()
    for language, line, body in _fences(path):
        # Plain JSON is checked. Use `json invalid-request` for a deliberate counterexample.
        if language != "json":
            continue
        location = f"{path}:{line}"
        try:
            arguments = json.loads(body)
        except ValueError as exc:
            pytest.fail(f"{location}: {exc}")
        assert isinstance(arguments, dict), f"{location}: expected a JSON object"
        symbols = arguments.get("symbols")
        if "terms" in arguments:
            name = "synapse_orient"
        elif ("matches" in arguments and "symbols" not in arguments) or (
            isinstance(symbols, list)
            and all(isinstance(symbol, dict) for symbol in symbols)
            and {"coverage", "group_fields", "site_fields"} & arguments.keys()
        ):
            continue
        else:
            name = "synapse_inspect"
            if arguments.get("mode") == "definition":
                name = "synapse_inspect (trusted)"
        try:
            validate(arguments, tools[name].inputSchema)
        except ValidationError as exc:
            raise AssertionError(f"{location}: {name}: {exc.message}") from exc
        checked.add(name)
    return checked


def test_documented_cli_examples() -> None:
    parser = build_parser()
    pages = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]
    assert sum(_check_cli_examples(path, parser) for path in pages) > 0


def test_documented_mcp_examples(mcp_tools: dict[str, Tool]) -> None:
    checked = _check_mcp_examples(ROOT / "docs/tools.md", mcp_tools)
    assert {"synapse_orient", "synapse_inspect"} <= checked


def test_cli_examples_detect_unknown_options(tmp_path: Path) -> None:
    page = tmp_path / "example.md"
    page.write_text("```sh\nsynapse doctor --missing-option\n```\n", encoding="utf-8")
    with pytest.raises(AssertionError, match=r"example.md:2: synapse doctor --missing-option"):
        _check_cli_examples(page, build_parser())


@pytest.mark.parametrize(
    ("invalid_request", "tool"),
    [
        ('{"terms":["doctor"],"unknown":true}', "synapse_orient"),
        ('{"symbols":["py:main"],"coverage":true}', "synapse_inspect"),
    ],
)
def test_mcp_examples_check_requests_and_skip_other_blocks(
    tmp_path: Path, mcp_tools: dict[str, Tool], invalid_request: str, tool: str
) -> None:
    page = tmp_path / "example.md"
    examples = (
        '```json\n{"terms":["doctor"]}\n```\n'
        '```json\n{"symbols":["py:main"]}\n```\n'
        '```json\n{"group_fields":["h"],"symbols":[{"h":"py:main"}]}\n```\n'
        '```json invalid-request\n{"symbols":["py:main"],"unknown":true}\n```\n'
    )
    page.write_text(examples, encoding="utf-8")
    assert _check_mcp_examples(page, mcp_tools) == {"synapse_orient", "synapse_inspect"}
    page.write_text(examples + f"```json\n{invalid_request}\n```\n", encoding="utf-8")
    with pytest.raises(AssertionError, match=rf"example.md:14: {tool}: Additional properties"):
        _check_mcp_examples(page, mcp_tools)
