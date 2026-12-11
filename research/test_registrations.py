"""Run with python -m pytest -q -s research/test_registrations.py."""

import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from statistics import median
from time import perf_counter

import pytest

from research.registrations import (
    MAX_EXPRESSION_BYTES,
    MAX_FILE_BYTES,
    MAX_SITES,
    scan_registrations,
)
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace, parse_source
from synapse.core.models import Symbol
from synapse.core.navigation import InspectRequest, estimate_tokens, inspect_symbols
from synapse.core.workspace import db_path
from tests.core.navigation.builders import decode_inspection


@dataclass(frozen=True, slots=True)
class Sample:
    path: str
    language: str
    symbol: str
    source: str
    line: int
    expression: str
    baseline_sites: int


_SAMPLES = (
    Sample(
        "service.ts",
        "typescript",
        "CommandService",
        "export class CommandService {\n"
        + "".join(f"  method{i}() {{}}\n" for i in range(60))
        + "}\n"
        "registerSingleton(\n"
        "  ICommandService,\n"
        "  CommandService,\n"
        "  InstantiationType.Delayed,\n"
        ");\n"
        "registerSingleton(CommandService, Other);\n"
        "registerSingleton(ICommandService, wrap(CommandService));\n"
        "function local(CommandService: unknown) {\n"
        "  registerSingleton(ICommandService, CommandService);\n"
        "}\n"
        "// registerSingleton(ICommandService, CommandService);\n"
        'const example = "registerSingleton(ICommandService, CommandService)";\n',
        63,
        "registerSingleton(\n  ICommandService,\n  CommandService,\n"
        "  InstantiationType.Delayed,\n)",
        0,
    ),
    Sample(
        "Service.cs",
        "csharp",
        "CommandService",
        "builder.Services.AddSingleton<ICommandService, CommandService>();\n"
        "class CommandService {}\n"
        "class Startup {\n"
        "  void Configure() { builder.Services.AddSingleton<ICommandService, CommandService>(); }\n"
        "}\n"
        "interface ICommandService {}\n",
        1,
        "builder.Services.AddSingleton<ICommandService, CommandService>()",
        1,
    ),
    Sample(
        "service.py",
        "python",
        "CommandService",
        "class CommandService: pass\n"
        "binder.bind(ICommandService, to=CommandService, scope=singleton)\n"
        "def local(CommandService):\n"
        "    binder.bind(ICommandService, to=CommandService)\n"
        "other.bind(ICommandService, to=CommandService)\n",
        2,
        "binder.bind(ICommandService, to=CommandService, scope=singleton)",
        0,
    ),
    Sample(
        "service.go",
        "go",
        "NewCommandService",
        "package app\n"
        'import "go.uber.org/fx"\n'
        "func NewCommandService() {}\n"
        "var Module = fx.Provide(NewCommandService, NewOtherService)\n"
        "var Example = fx.Invoke(NewCommandService)\n"
        "func local() { _ = fx.Provide(NewCommandService) }\n",
        4,
        "fx.Provide(NewCommandService, NewOtherService)",
        0,
    ),
)


def _select(path: Path, language: str, source: bytes, name: str) -> Symbol:
    return next(
        symbol
        for symbol in parse_source(path, language, source, path.parent).symbols
        if symbol.name == name
    )


@pytest.mark.parametrize("sample", _SAMPLES, ids=lambda sample: sample.language)
def test_probe_against_real_inspection(sample: Sample, tmp_path: Path) -> None:
    path = tmp_path / sample.path
    source = sample.source.encode()
    path.write_bytes(source)
    symbol = _select(path, sample.language, source, sample.symbol)
    index_workspace(tmp_path)
    wire = inspect_symbols(
        SymbolIndex(db_path(tmp_path)),
        InspectRequest(symbols=(symbol.id,)),
        workspace_root=tmp_path,
    )
    baseline = decode_inspection(wire)
    record = baseline["symbols"][0]
    target_lines = range(sample.line, sample.line + sample.expression.count("\n") + 1)
    baseline_sites = [
        (group, use)
        for group in ("callers", "refs_in")
        for relation in record.get(group, ())
        for file_index, line, _, _, use in relation["sites"]
        if baseline["files"][file_index] == sample.path and line in target_lines
    ]

    assert len(baseline_sites) == sample.baseline_sites
    assert all(group == "refs_in" for group, _ in baseline_sites)
    assert sample.expression not in record["src"]["text"]
    result = scan_registrations(symbol, source)
    assert (result.status, result.matches, result.omitted) == ("scanned", 1, 0)
    assert result.evidence == "same-file-spelling"
    site = result.sites[0]
    assert (site.file, site.line, site.end_line, site.expression) == (
        sample.path,
        sample.line,
        target_lines[-1],
        sample.expression,
    )
    line = source.splitlines()[site.argument_line - 1]
    assert line[site.argument_byte_column - 1 :].startswith(sample.symbol.encode())
    assert site.argument == sample.symbol

    times = []
    for _ in range(100):
        started = perf_counter()
        scan_registrations(symbol, source)
        times.append((perf_counter() - started) * 1_000_000)
    probe_wire = json.dumps(asdict(result), ensure_ascii=False, separators=(",", ":"))
    print(
        json.dumps(
            {
                "language": sample.language,
                "root_file_bytes": len(source),
                "inspect_tokens": estimate_tokens(wire),
                "baseline_sites": baseline_sites,
                "probe_tokens": estimate_tokens(probe_wire),
                "probe_median_us": round(median(times), 1),
            }
        )
    )


def test_caps_and_explicit_coverage(tmp_path: Path) -> None:
    source = (
        "class CommandService {}\n"
        + "registerSingleton("
        + "a" * MAX_EXPRESSION_BYTES
        + ", CommandService);\n"
        + "registerSingleton(IService, CommandService);\n" * (MAX_SITES + 2)
    ).encode()
    symbol = _select(tmp_path / "large.ts", "typescript", source, "CommandService")
    result = scan_registrations(symbol, source)
    assert (result.status, result.matches, result.omitted) == ("scanned", MAX_SITES + 3, 3)
    assert [site.line for site in result.sites] == list(range(3, 3 + MAX_SITES))
    assert scan_registrations(symbol, b" " * (MAX_FILE_BYTES + 1)).status == "source-too-large"
    assert scan_registrations(symbol, source + b"\xff").status == "invalid-utf8"
    assert scan_registrations(symbol, source + b"\nfunction {").status == "syntax-errors"
    assert (
        scan_registrations(replace(symbol, language="rust"), source).status
        == "unsupported-language"
    )


def test_scope_and_changed_selection(tmp_path: Path) -> None:
    source = b"class CommandService {}\nregisterSingleton(IService, CommandService);\n"
    path = tmp_path / "service.ts"
    symbol = _select(path, "typescript", source, "CommandService")
    assert scan_registrations(symbol, b"\n" + source).status == "selection-outside-scope"
    assert (
        scan_registrations(symbol, source + b"class CommandService {}\n").status
        == "selection-outside-scope"
    )
    nested = b"function scope() { class CommandService {} }\n"
    symbol = _select(path, "typescript", nested, "CommandService")
    assert scan_registrations(symbol, nested).status == "selection-outside-scope"


def test_spelling_can_match_a_rebound_name(tmp_path: Path) -> None:
    source = (
        b"class CommandService: pass\n"
        b"CommandService = OtherService\n"
        b"binder.bind(IService, to=CommandService)\n"
    )
    symbol = _select(tmp_path / "service.py", "python", source, "CommandService")
    result = scan_registrations(symbol, source)
    assert result.sites[0].expression == "binder.bind(IService, to=CommandService)"
    assert not hasattr(result.sites[0], "resolution")
    assert not hasattr(result.sites[0], "target")


def test_comments_do_not_count_as_arguments(tmp_path: Path) -> None:
    source = (
        b"class CommandService {}\n"
        b"registerSingleton(/*comment*/ CommandService, Other);\n"
        b"registerSingleton(IService, /*comment*/ CommandService);\n"
        b"registerSingleton(IService, CommandService.Factory);\n"
        b"other.registerSingleton(IService, CommandService);\n"
        b"registerSingleton(IService);\n"
    )
    symbol = _select(tmp_path / "service.ts", "typescript", source, "CommandService")
    result = scan_registrations(symbol, source)
    assert [site.line for site in result.sites] == [3]


def test_near_file_limit_reports_all_omissions(tmp_path: Path) -> None:
    declaration = b"class CommandService {}\n"
    registration = b"registerSingleton(IService, CommandService);\n"
    count = (MAX_FILE_BYTES - len(declaration)) // len(registration)
    source = declaration + registration * count
    symbol = _select(tmp_path / "large.ts", "typescript", source, "CommandService")
    times = []
    for _ in range(5):
        started = perf_counter()
        result = scan_registrations(symbol, source)
        times.append((perf_counter() - started) * 1_000)
    assert (result.status, result.matches, result.omitted) == ("scanned", count, count - MAX_SITES)
    assert len(result.sites) == MAX_SITES
    probe_wire = json.dumps(asdict(result), ensure_ascii=False, separators=(",", ":"))
    print(
        json.dumps(
            {
                "root_file_bytes": len(source),
                "matches": result.matches,
                "omitted": result.omitted,
                "probe_tokens": estimate_tokens(probe_wire),
                "probe_median_ms": round(median(times), 1),
            }
        )
    )
