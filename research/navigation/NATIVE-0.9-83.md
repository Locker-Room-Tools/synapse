# 0.9 cycle 83 · Navigation diagnostics

**Doctor now distinguishes structural navigation from support for
verified call paths.** Both outcomes are healthy. The existing
`server_instructions` message describes the fresh server that doctor
started. It cannot establish the state of another client, whether a
particular path is current or why verification might be unavailable.

## Installed comparison

The [cycle 82 baseline](NATIVE-0.9-82.md) again produced identical
JSON reports in each pair with and without the Go helper. The
[extended driver](native82.py) then ran a freshly built wheel on a
clean install and after replacing v0.8.0. Each used the same Go
fixture, an isolated Codex home and a private data directory.

| Managed helper | Explicit trust | Doctor text and JSON | Independent Start → Leaf check |
| --- | --- | --- | --- |
| Missing | Yes | Structural navigation | Structural |
| Active | No | Structural navigation | Structural |
| Active | Yes | Structural navigation and verified call paths | Verified again after an edit |

Both installations matched all three cases. All six JSON runs kept
the same 11 successful checks. Within each installation only the
`server_instructions` message differed. The driver also checked the
ordinary setup output before and after replacement. The v0.8.0 CLI
retained its generic message. Current setup reported structural
navigation without trust. No interactive client was involved.

## Implementation and limits

The [server](../../src/synapse/mcp/server.py) and
[doctor](../../src/synapse/cli/doctor.py) share the two existing
[handshake texts](../../src/synapse/mcp/instructions.py). Doctor
recognizes their prefixes so an appended update notice does not
affect the result. Unrecognized instructions keep the generic
message. A missing tool remains a failure and missing instructions
still produce a warning. A reference to the coverage label in
unrelated text cannot enable the verified message.

Both instruction strings matched the previous wheel byte for byte.
The MCP probe was unchanged. It initializes one server, lists tools
and calls orient once. Only the research driver calls inspect to
check the outcome. The change adds no tool, extra analysis, trust
grant, download or MCP parameter. The [CLI tests](../../tests/cli/test_doctor.py)
cover rendering, update notices, unknown text and missing tools.

[Cycle 84](NATIVE-0.9-84.md) checked how to stage and replace an approved local Go helper.

## Reproduction

Use the [cycle 82 prerequisites](NATIVE-0.9-82.md#reproduction) on
macOS arm64 with Python 3.14.4 and Go 1.26.2. Set `old` to the
retained cycle 82 directory with its release and development wheels.
The baseline development wheel SHA-256 was
`d0278b55a5753be324e24470228dff2416b99c0e26760e593897a11f43f5d143`.
The cycle 83 wheel SHA-256 was
`5823ad1f772f92ac7e1f36ac8022a8f0d50d72f47a252abaa0f98a0921499787`.

```sh
(
  set -eu
  umask 077
  b=$(mktemp -d "$PWD/.ai/doctor83.XXXXXX")
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native82 "$old" > "$b/before.log" 2>&1
  uv build --offline --wheel --out-dir "$b/current"
  cp -R "$old/release" "$b/release"
  uv run --offline --no-sync --with tiktoken==0.14.0 python -u \
    -m research.navigation.native82 "$b" --diagnostics > "$b/after.log" 2>&1
  grep -E '^(arm |navigation |identical |verified |integration )' "$b"/*.log
)
.venv/bin/python -m pytest -q tests research/navigation
```

The run passed 3303 tests with 20 skips and one AnyIO pytest deprecation
warning. Ruff and strict mypy passed on the source, tests and replay.
The installed comparison covered Codex and Go on one macOS host.
