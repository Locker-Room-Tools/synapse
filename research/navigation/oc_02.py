"""OpenCode registration controls for the OC-01 package lifecycle."""

import json
from pathlib import Path

from research.navigation.opencode_09x_09 import Replay

CLI = {"type": "local", "enabled": True, "command": ["synapse", "serve"]}
OTHER = {
    "type": "local",
    "command": [
        "python",
        "-c",
        "from mcp.server.fastmcp import FastMCP; FastMCP('other').run()",
    ],
}


def check_servers(run: Replay, root: Path, phase: str, expected: str, revision: int) -> None:
    original = run.config.read_bytes()
    for case, entries, namespace, names in (
        ("standard", {"synapse": CLI}, "synapse", ["synapse"]),
        ("alias", {"personal": CLI}, "personal", ["personal"]),
        ("other", {"personal": OTHER}, "synapse", ["personal", "synapse"]),
    ):
        label = f"{phase}-{case}"
        config = {**json.loads(original), "mcp": entries}
        run.config.write_text(json.dumps(config))
        before = run.config.read_bytes()
        with run.host(root, label):
            run.plugin_state(root, active=True)
            for name in names:
                run.ready(root, name)
            assert run.roundtrip(root, label, "Alpha.cs", 42, namespace) == expected
            servers = run.servers(root)
            assert sorted(row["name"] for row in servers) == names, servers
            assert all(row["status"]["status"] == "connected" for row in servers), servers
            run.check_skill(root, revision)
            assert run.config.read_bytes() == before
        if phase == "offline":
            (package,) = config["plugins"]
            run.run(root, run.binary, "plugin", "remove", package)
            assert json.loads(run.config.read_text()) == {**config, "plugins": []}
            with run.host(root, f"removed-{case}"):
                run.plugin_state(root, active=False)
                run.ready(root, next(iter(entries)))
                assert [row["name"] for row in run.servers(root)] == list(entries)
                assert not run.skills(root)
                if case != "other":
                    assert (
                        run.roundtrip(root, f"removed-{case}", "Alpha.cs", 42, namespace)
                        == expected
                    )
            run.run(root, run.binary, "plugin", "add", package)
            assert json.loads(run.config.read_text()) == config
    run.config.write_bytes(original)
