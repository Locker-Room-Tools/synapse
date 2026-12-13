"""Fresh ambiguous cross-file cases for the cycle 64 qualified-name comparison."""

from dataclasses import replace

from research.benchmarks.lookup64 import TRIAL as BASE
from research.benchmarks.lookup64 import main
from research.benchmarks.trial63 import Flow

TASKS: tuple[Flow, ...] = (
    (
        "serde_json-1.0.154",
        "peek read.rs de.rs IoRead",
        "For Deserializer using IoRead, cite the read.peek delegation and the line in IoRead "
        "that caches a newly read byte. What happens when a byte is already buffered, "
        "and how is an iterator error handled?",
        ("src/de.rs", 219, 220),
        ("src/read.rs", 289, 296),
    ),
    (
        "yaml.v3@v3.0.1",
        "Decode unmarshal yaml.go decode.go",
        "For Node.Decode, cite the unmarshal call and dispatch to mapping in decoder.unmarshal. "
        "When is the output dereferenced and what happens to collected type errors?",
        ("yaml.go", 142, 149),
        ("decode.go", 484, 510),
    ),
    (
        "url-2.5.9",
        "parse parse_url lib.rs parser.rs",
        "For ParseOptions.parse, cite the parse_url call and the parse_scheme attempt. "
        "Which base URL is supplied to Parser and what happens on scheme success?",
        ("src/lib.rs", 304, 313),
        ("src/parser.rs", 373, 376),
    ),
    (
        "uuid@v1.6.0",
        "Value String sql.go uuid.go",
        "Trace UUID.Value into UUID.String. Cite the String call and the hexadecimal "
        "encoding call. What is the buffer size and which error accompanies the driver value?",
        ("sql.go", 57, 58),
        ("uuid.go", 244, 246),
    ),
    (
        "axum-0.8.9",
        "call_with_state boxed.rs Router routing",
        "For MakeErasedRouter, cite the call into its router and the first path_router call "
        "inside Router.call_with_state. What happens on a path-router success and what "
        "two fallback stages follow on misses?",
        ("src/boxed.rs", 123, 124),
        ("src/routing/mod.rs", 417, 418),
    ),
    (
        "tracing-core-0.1.36",
        "downgrade registrar register_dispatch callsite.rs",
        "For the locked Dispatchers implementation, cite where register_dispatch pushes "
        "the registrar and where Kind downgrades a scoped subscriber. What entries are "
        "retained before the push and how do global and scoped downgrades differ?",
        ("src/callsite.rs", 551, 554),
        ("src/dispatcher.rs", 814, 817),
    ),
)
TRIAL = replace(BASE, count=len(TASKS))


if __name__ == "__main__":
    main(TASKS, TRIAL)
