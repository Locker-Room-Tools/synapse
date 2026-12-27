# Look up a saved Swift definition

Use `await inspect_swift_definition(root, sourcekit_lsp, file, line, column)`
to open one local declaration from a **saved** Swift identifier. This
opt-in pilot starts a new SourceKit-LSP process per request. It can take
several seconds. Ordinary indexing never activates it.
The result is a source reference. It adds no calls or edges.

## Enable saved definitions on MCP stdio

After reviewing the package and toolchain, configure the MCP server with
the exact trusted directory and the absolute path to SourceKit-LSP.
On macOS, run this from a shell with Synapse on PATH.

```sh
export SYNAPSE_TRUSTED_WORKSPACE="$(cd /path/to/Probe && pwd -P)"
synapse serve --workspace "$SYNAPSE_TRUSTED_WORKSPACE" \
  --swift-sourcekit-lsp "$(xcrun --find sourcekit-lsp)"
```

To use a trusted host PATH, omit the argument to `--swift-sourcekit-lsp`.
The server checks absolute PATH entries in order for an external executable.
An explicit path always wins, even when invalid. Without the flag the
server skips Swift discovery. Discovery never runs SourceKit-LSP.

The flag requires an explicit workspace. Omit Java options and
`--approve-manifest`. Missing or mismatched trust, an unsupported package
or a missing or non-executable file at startup leaves structural navigation
available and prints a warning on stderr. Fix the issue and restart.
Startup checks the path and permissions. An executable that fails during
lookup yields a gap. The flag disables ignore-file creation for this server.

Python hosts can instead set `SYNAPSE_NO_IGNORE_BOOTSTRAP=1` and pass the
approved executable directly:

```python
import os
from pathlib import Path
from synapse.mcp.server import run

run(
    Path(os.environ["SYNAPSE_TRUSTED_WORKSPACE"]),
    sourcekit_lsp=Path(os.environ["SWIFT_LSP"]).resolve(strict=True),
)
```

Only an explicit host configuration with an exact root grant adds `mode="definition"`
to the existing `synapse_inspect` schema. No client argument grants trust
or selects an executable. Ordinary inspection stays structural. Check
the advertised modes before requesting a definition. If the mode is absent,
use ordinary inspection. Only saved Swift identifiers are supported.
For Java, [verify a proposed path](../java/README.md#verify-a-java-call-from-the-cli)
or use the [fixed call lookup from Python](../java/README.md#go-to-a-fixed-call-target-from-an-embedding-host).

Use one containing handle
or stable ID, one-based line and UTF-8 byte column, and omit focus.
The result contains `definition` or `definition_rejected` and bounded
coverage with scope `saved-swift-definition`. Follow `definition.h` with
ordinary inspection. On rejection use ordinary inspection for saved
source and check whether the index needs refreshing.

## Try it on macOS

Use a Python environment with this Synapse build, the Swift grammar
(`synapse grammars install`) and an approved local Apple Swift 6 toolchain.
This example creates its own flat, dependency-free SwiftPM package and
uses a temporary index. It grants trust only to that package. The client
gets the caller handle from orient and requests the one-argument overload
over stdio. Run in Bash.

```bash
(
set -eu
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir "$work/Probe"
export SYNAPSE_TRUSTED_WORKSPACE="$(cd "$work/Probe" && pwd -P)"
export SYNAPSE_DATA_DIR="$work/index"
export XDG_CONFIG_HOME="$work/config"
export SWIFT_LSP="$(xcrun --find sourcekit-lsp)"
cat > "$work/Probe/Package.swift" <<'SWIFT'
// swift-tools-version: 6.0
import PackageDescription
let package = Package(name: "Probe", targets: [.target(name: "Probe", path: ".")])
SWIFT
cat > "$work/Probe/Fees.swift" <<'SWIFT'
struct Fees {
    static func price() -> Int { 11 }
    static func price(_ n: Int) -> Int { 12 }
}
SWIFT
echo 'func quote() -> Int { Fees.price(7) }' > "$work/Probe/Order.swift"
python - <<'PY'
import asyncio
import json
import os
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

root = Path(os.environ["SYNAPSE_TRUSTED_WORKSPACE"])

async def main():
    params = StdioServerParameters(
        command="synapse",
        args=["serve", "--workspace", str(root),
              "--swift-sourcekit-lsp", os.environ["SWIFT_LSP"]],
        env=dict(os.environ),
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        result = await client.call_tool("synapse_orient", {"terms": ["quote"]})
        page = json.loads(result.content[0].text)
        row = page["matches"][0]
        handle = row[page["match_fields"].index("h")] if "match_fields" in page else row["h"]
        column = (root / "Order.swift").read_bytes().index(b"price") + 1
        reply = await client.call_tool("synapse_inspect", {
            "mode": "definition", "symbols": [handle], "line": 1, "column": column
        })
        print(reply.content[0].text)
        definition = json.loads(reply.content[0].text)["definition"]
        assert definition["file"] == "Fees.swift" and "{ 12 }" in definition["source"]

try:
    asyncio.run(main())
finally:
    request_watch_stop(root)
    assert wait_for_watch_to_stop(root)
PY
)
```

## Input contract

- The embedding host approves the canonical absolute root through
  `SYNAPSE_TRUSTED_WORKSPACE` and passes a canonical absolute executable
  path outside it. Do not derive either approval from repository settings.
  Keep the toolchain and trust grant stable for the whole operation.
- Use the exact three-line manifest above with LF endings. The package
  and target names may both change to the same ASCII identifier starting
  with a letter. Other manifest shapes, dependencies and build settings
  are unsupported. The restriction avoids executing arbitrary manifest
  logic. The trusted compiler and server still run with host privileges.
- Use a dedicated directory containing only regular, single-link UTF-8
  Swift files. File stems allow ASCII letters, digits, underscores and
  hyphens. The limit is 64 files and 4 MiB total including the manifest.
  Keep metadata, build products, the index and ignore files outside.
  All files must be indexed.
- Supply the exact filename and the one-based line and UTF-8 byte column
  of the first byte of a simple identifier. Only a single matching local
  name point from SourceKit-LSP can bind. External and ambiguous results
  yield gaps. The server session has a 60-second timeout.

## Saved source only

Synapse opens a private copy of the captured bytes and uses private home,
temporary and build directories. It checks the input inventory, hashes,
file identities, server identity and trust again, then uses the existing
index binder and a hash-verified source window. Reindex after saving
changes. A concurrent change can invalidate the answer. Coordinate
writers through consumption if a stronger guarantee is needed.

The direct Python lookup returns a JSON string up to 1,024 UTF-8 bytes containing
`h`, `file`, `line`, `source`, `truncated`, `provider` and `role`, or just
`gap`. Check `truncated` for declarations longer than five lines.
Treat gaps such as `untrusted`, `unsupported-package`, `unsupported-site`,
`stale`, `ambiguous`, `budget` or `unavailable` as missing evidence.
MCP nests a successful result under `definition` and maps a gap to
`definition_rejected`. The complete inspect response stays within
the normal 2,400 estimated token limit.

No editor buffers are read, saved or synchronized. Never present this as
the answer for an unsaved draft, even if another editor reports a clean
file. This pilot was exercised on macOS arm64 with Apple Swift 6.4.
