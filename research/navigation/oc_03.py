"""Pack the local OpenCode plugin and verify the installed npm payload."""

from research.navigation.opencode_09x_09 import ROOT, SKILL

SOURCE = ROOT / "plugins/opencode"
FILES = {
    "package.json": SOURCE / "package.json",
    "index.js": SOURCE / "index.js",
    "engine.py": SOURCE / "engine.py",
    "bootstrap.py": ROOT / "plugins/synapse/bootstrap.py",
    "requirements.txt": ROOT / "plugins/synapse/requirements.txt",
    "README.md": SOURCE / "README.md",
    "LICENSE": ROOT / "LICENSE",
    **{
        f"skills/{SKILL}/{name}": ROOT / "src/synapse/skills" / SKILL / name
        for name in ("SKILL.md", "agents/openai.yaml", "references/evidence-semantics.md")
    },
}
