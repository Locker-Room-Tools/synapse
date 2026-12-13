"""Fresh cross-file lookups with and without same-file collisions."""

from dataclasses import replace

from research.benchmarks.lookup64 import main
from research.benchmarks.lookup66 import TRIAL as BASE
from research.benchmarks.trial63 import Flow

TASKS: tuple[Flow, ...] = (
    (
        "click",
        "format_options write_dl core.py formatting.py",
        "Cite Command.format_options calling write_dl and the table measurement inside "
        "HelpFormatter.write_dl. Which records are collected, when is the section "
        "written, and what happens for a width list of length three?",
        ("core.py", 1200, 1210),
        ("formatting.py", 224, 239),
    ),
    (
        "dotenv",
        "DotEnv parse parse_stream main.py parser.py",
        "Cite the parse_stream call in DotEnv.parse and the parse_binding call inside "
        "parse_stream. What stops the loop and which mappings are yielded by DotEnv.parse?",
        ("main.py", 91, 93),
        ("parser.py", 179, 182),
    ),
    (
        "httpx",
        "iter_bytes decode ByteChunker _models.py _decoders.py",
        "In Response.iter_bytes cite the first chunker.decode in the raw stream loop "
        "and the buffer write for incoming content in ByteChunker.decode. What is fed "
        "to that decode and what happens to a short final chunk in a batch?",
        ("_models.py", 884, 899),
        ("_decoders.py", 237, 241),
    ),
    (
        "jsonschema",
        "is_type validators.py _types.py TypeChecker",
        "Cite the TYPE_CHECKER.is_type delegation in the generated Validator and "
        "the checker lookup in TypeChecker.is_type. For an unknown type, name the "
        "exception raised at each layer and whether the cause is displayed.",
        ("validators.py", 452, 454),
        ("_types.py", 94, 116),
    ),
    (
        "httpcore",
        "handle_request _sync/http_proxy.py _sync/connection.py ForwardHTTPConnection",
        "Cite the delegation in ForwardHTTPConnection.handle_request and the initial "
        "origin check in synchronous HTTPConnection.handle_request. How is the proxy "
        "target built and what happens for an incompatible origin?",
        ("_sync/http_proxy.py", 191, 206),
        ("_sync/connection.py", 69, 70),
    ),
    (
        "http-1.5.0",
        "parse_full parse authority.rs uri/mod.rs",
        "Cite the authority parse call in parse_full and the validation call in "
        "Authority::parse. For a schemeless URI when is InvalidFormat returned, "
        "and how are mismatched brackets mapped?",
        ("src/uri/mod.rs", 823, 848),
        ("src/uri/authority.rs", 89, 90),
    ),
)
TRIAL = replace(BASE, count=len(TASKS))


if __name__ == "__main__":
    main(TASKS, TRIAL)
