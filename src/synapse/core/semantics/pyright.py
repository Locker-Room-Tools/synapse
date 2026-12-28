"""Direct calls from a pinned Pyright server on one captured Python project."""

import asyncio
import json
import os
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import ClassVar

from tree_sitter import Language, Node, Parser, Query, QueryCursor

from synapse.core.languages import get_installed_language
from synapse.core.semantics.evidence import Evidence, Location, Snapshot
from synapse.core.semantics.lsp import Lsp, Row
from synapse.core.semantics.process import async_process, cancellable

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]
type Span = tuple[int, ...]


@dataclass(frozen=True, slots=True)
class _Function:
    owner: Location
    sites: dict[Span, Location]
    method: bool


@dataclass(frozen=True, slots=True)
class _Document:
    functions: dict[Span, _Function]
    imports: dict[Span, tuple[Span, Span]]
    assignments: dict[Span, Span]


@lru_cache
def _assignment_query(language: Language) -> Query:
    return Query(
        language,
        "(assignment left: (attribute object: (identifier) @receiver "
        "attribute: (identifier) @attr))",
    )


def _span(value: Row) -> Span:
    coords = tuple(value[end][key] for end in ("start", "end") for key in ("line", "character"))
    if any(type(n) is not int or n < 0 for n in coords) or coords[:2] >= coords[2:]:
        raise ValueError("Invalid Pyright range")
    return coords


def _definitions(module: Node) -> Iterator[tuple[Node, bool]]:
    for node in module.named_children:
        if node.type == "function_definition":
            yield node, False
        elif node.type == "class_definition" and (body := node.child_by_field_name("body")):
            for child in body.named_children:
                if child.type == "function_definition":
                    yield child, True


def _document(file: str, raw: bytes) -> _Document:
    """Capture direct calls, from-imports and attribute assignments."""
    language = get_installed_language("python")
    tree = Parser(language).parse(raw)
    if tree.root_node.has_error:
        raise ValueError("Invalid Python syntax")

    def location(node: Node) -> Location:
        start, end = node.start_byte, node.end_byte
        line, column = node.start_point
        prefix = raw[start - column : start].decode("utf-8-sig")
        offset = len(prefix.encode("utf-16-le")) // 2
        width = len(raw[start:end].decode().encode("utf-16-le")) // 2
        return Location(file, start, end, (line, offset, line, offset + width))

    imports = {}
    for statement in tree.root_node.named_children:
        if statement.type != "import_from_statement":
            continue
        module = statement.child_by_field_name("module_name")
        if not module:
            continue
        if module.type == "relative_import":
            module = module.named_children[-1]
        if module.type != "dotted_name":
            continue
        point = location(module.named_children[-1]).original
        for item in statement.children_by_field_name("name"):
            source = location(item.child_by_field_name("name") or item).original
            alias = item.child_by_field_name("alias")
            imports[location(alias).original if alias else source] = point, source

    functions: dict[Span, _Function] = {}
    for fn, method in _definitions(tree.root_node):
        if fn.children[0].type == "async":
            continue
        name, body = fn.child_by_field_name("name"), fn.child_by_field_name("body")
        if not name or not body or raw[body.start_byte : body.end_byte] in (b"...", b"pass"):
            continue
        owner = location(name)
        sites: dict[Span, Location] = {}
        stack = [body]
        while stack:
            node = stack.pop()
            if node.type in (
                "function_definition",
                "decorated_definition",
                "class_definition",
                "lambda",
                "generator_expression",
            ):
                continue
            if node.type == "yield":
                break
            if node.type == "call":
                callee = node.child_by_field_name("function")
                if callee and callee.type == "identifier":
                    site = location(callee)
                    sites[site.original] = site
            stack.extend(node.named_children)
        else:
            functions[owner.original] = _Function(owner, sites, method)
    assignments = {
        location(match["attr"][0]).original: location(match["receiver"][0]).original
        for _, match in QueryCursor(_assignment_query(language)).matches(tree.root_node)
    }
    return _Document(functions, imports, assignments)


def _check_config(sources: Mapping[str, bytes]) -> None:
    config = json.loads(sources["pyrightconfig.json"])
    if (
        not isinstance(config, dict)
        or set(config) - {"pythonVersion", "typeCheckingMode", "extraPaths", "stubPath"}
        or config.get("pythonVersion") != f"{sys.version_info.major}.{sys.version_info.minor}"
        or config.get("typeCheckingMode", "basic") != "basic"
    ):
        raise ValueError("Unsupported Pyright configuration")
    paths = config.get("extraPaths", [])
    if not isinstance(paths, list):
        raise ValueError("Invalid Pyright search paths")
    if "stubPath" in config:
        paths = [*paths, config["stubPath"]]
    directories = {parent for name in sources for parent in Path(name).parents}
    for folder in paths:
        if (
            not isinstance(folder, str)
            or not folder
            or folder.startswith("~")
            or "$" in folder
            or Path(folder).is_absolute()
            or ".." in Path(folder).parts
            or Path(folder) not in directories
        ):
            raise ValueError("Expected captured local Pyright search directories")


def _stage(root: Path, sources: Mapping[str, bytes]) -> None:
    _check_config(sources)
    for name, raw in sources.items():
        path = root / name
        if (
            path.resolve().relative_to(root).as_posix() != name
            or name != "pyrightconfig.json"
            and path.suffix not in (".py", ".pyi")
        ):
            raise ValueError("Invalid Pyright input")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


@dataclass(frozen=True, slots=True)
class PyrightCalls:
    VERSION: ClassVar[str] = "1.1.414"
    node: Path
    server: Path

    def _check_tools(self, root: Path) -> None:
        for path in (self.node, self.server, Path(sys.executable)):
            if (
                not path.is_absolute()
                or not path.is_file()
                or path.is_relative_to(root)
                or path.resolve().is_relative_to(root)
            ):
                raise ValueError("Expected external Pyright tools")
        self.check_package(self.server.parent)

    @classmethod
    def check_package(cls, directory: Path) -> None:
        package = json.loads((directory / "package.json").read_bytes())
        if (
            not isinstance(package, dict)
            or package.get("name") != "pyright"
            or package.get("version") != cls.VERSION
        ):
            raise ValueError("Unexpected Pyright version")

    def preflight(self, root: Path, sources: Mapping[str, bytes]) -> None:
        self._check_tools(root)
        _check_config(sources)

    def __call__(self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        if cancel.is_set():
            return {}
        self._check_tools(snapshot.root)
        if "pyrightconfig.json" not in sources or snapshot != Snapshot.capture(
            snapshot.root,
            sources,
            provider="Pyright",
            version=self.VERSION,
            build=sys.executable,
            generation=snapshot.generation,
        ):
            raise ValueError("Invalid Pyright snapshot")
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            _stage(root, sources)
            return asyncio.run(cancellable(self._run(snapshot, root, sources), cancel)) or {}

    async def _run(self, snap: Snapshot, root: Path, sources: Mapping[str, bytes]) -> Batch:
        env = dict(os.environ, PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1")
        for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            env.pop(key, None)
        async with (
            asyncio.timeout(30),
            async_process(
                self.server.parent, self.node, str(self.server), "--stdio", lsp=True, env=env
            ) as proc,
        ):
            client = Lsp(proc, settings={"python": {"pythonPath": sys.executable}})
            result = await client.request(
                "initialize",
                dict(
                    processId=os.getpid(),
                    rootUri=root.as_uri(),
                    workspaceFolders=[dict(name="project", uri=root.as_uri())],
                    capabilities=dict(
                        workspace=dict(configuration=True), textDocument=dict(diagnostic={})
                    ),
                ),
            )
            capabilities = result["capabilities"]
            if (
                not capabilities.get("callHierarchyProvider")
                or capabilities.get("positionEncoding", "utf-16") != "utf-16"
            ):
                raise ValueError("Unsupported Pyright capabilities")
            await client.send(method="initialized", params={})
            docs = {
                (root / file).as_uri(): file
                for file in sorted(sources)
                if file.endswith((".py", ".pyi"))
            }
            for uri, file in docs.items():
                await client.send(
                    method="textDocument/didOpen",
                    params=dict(
                        textDocument=dict(
                            uri=uri,
                            languageId="python",
                            version=1,
                            text=sources[file].decode("utf-8-sig"),
                        )
                    ),
                )
            for uri in docs:
                report = await client.request(
                    "textDocument/diagnostic", dict(textDocument=dict(uri=uri))
                )
                if report["kind"] != "full" or any(
                    item["severity"] == 1 for item in report["items"]
                ):
                    raise ValueError("Pyright reported project errors")
            documents = {
                uri: _document(file, sources[file])
                for uri, file in docs.items()
                if file.endswith(".py")
            }
            batch = await _calls(client, snap, documents)
            await client.request("shutdown", None)
            await client.send(method="exit", params=None)
            await proc.wait()
            return batch


def _position(uri: str, point: Span) -> Row:
    return dict(textDocument=dict(uri=uri), position=dict(line=point[0], character=point[1]))


async def _reassigned(
    client: Lsp, documents: dict[str, _Document], refs: list[Row], module: Row
) -> bool:
    # References can merge aliases exported by different modules.
    for ref in refs:
        uri = ref["uri"]
        doc = documents.get(uri)
        if not doc or not doc.assignments:
            continue
        attr = _span(ref["range"])
        receiver = doc.assignments.get(attr)
        if receiver is None:
            continue
        definitions = await client.request("textDocument/definition", _position(uri, receiver))
        if definitions != [module]:
            continue
        marks = await client.request("textDocument/documentHighlight", _position(uri, attr))
        # DocumentHighlightKind.Write must cover this exact attribute.
        if any(m.get("kind") == 3 and _span(m["range"]) == attr for m in marks or []):
            return True
    return False


async def _local_call(
    client: Lsp, documents: dict[str, _Document], uri: str, site: Span, target: Row
) -> bool:
    # Hierarchy targets skip intervening re-exports, including external stubs.
    highlights = await client.request("textDocument/documentHighlight", _position(uri, site))
    spans = {_span(item["range"]) for item in highlights or []}
    if site not in spans:
        return False
    seen: set[str] = set()
    while uri in documents and uri not in seen:
        seen.add(uri)
        imports = documents[uri].imports
        bindings = spans.intersection(imports)
        if uri == target["uri"]:
            return not bindings and _span(target["selectionRange"]) in spans
        if len(bindings) != 1:
            return False
        module, source = imports[bindings.pop()]
        definitions = await client.request("textDocument/definition", _position(uri, module))
        if not definitions or len(definitions) != 1 or definitions[0]["uri"] not in documents:
            return False
        # An alias's references end at its binding. Ask about the imported name.
        refs = await client.request(
            "textDocument/references",
            _position(uri, source) | {"context": {"includeDeclaration": True}},
        )
        if await _reassigned(client, documents, refs or [], definitions[0]):
            return False
        uri = definitions[0]["uri"]
        spans = {_span(item["range"]) for item in refs or [] if item["uri"] == uri}
    return False


async def _calls(client: Lsp, snap: Snapshot, documents: dict[str, _Document]) -> Batch:
    batch: Batch = {}
    for uri, document in documents.items():
        for pos, function in document.functions.items():
            sites = function.sites
            if not sites:
                continue
            for candidate in sites.values():
                batch[candidate.file, candidate.start] = ()
            items = await client.request(
                "textDocument/prepareCallHierarchy",
                _position(uri, pos),
            )
            if (
                not items
                or len(items) != 1
                or items[0]["uri"] != uri
                or _span(items[0]["selectionRange"]) != pos
            ):
                continue
            edges = await client.request("callHierarchy/outgoingCalls", dict(item=items[0]))
            targets: dict[Span, list[Row]] = {}
            for edge in edges or []:
                for span in edge["fromRanges"]:
                    targets.setdefault(_span(span), []).append(edge["to"])
            for point, site in sites.items():
                matches = targets.get(point, [])
                if len(matches) != 1:
                    continue
                target = matches[0]
                dest = documents.get(target["uri"])
                if dest is None:
                    continue
                declaration = dest.functions.get(_span(target["selectionRange"]))
                if (
                    declaration is not None
                    and not declaration.method
                    and await _local_call(client, documents, uri, point, target)
                ):
                    fact = Evidence(
                        snap, site, "call", target["name"], (declaration.owner,), function.owner
                    )
                    batch[site.file, site.start] = (fact,)
    return batch
