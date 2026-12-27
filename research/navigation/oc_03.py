"""Pack the local OpenCode plugin and verify the installed npm payload."""

import base64
import hashlib
import json
import shutil
import tarfile
from pathlib import Path

from research.navigation.opencode_09x_09 import ROOT, SKILL, Replay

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


class PackedReplay(Replay):
    plugin_id = "synapse.opencode"

    def pack(self, directory: Path, url: str) -> tuple[str, str, str]:
        del self.env["SYNAPSE_SMOKE_SKILL"]
        node, npm = shutil.which("node"), shutil.which("npm")
        assert node and npm
        manifest = json.loads(FILES["package.json"].read_bytes())
        name, first = manifest["name"], manifest["version"]
        base, patch = first.rsplit(".", 1)
        second = f"{base}.{int(patch) + 1}"
        self.versions = (first, second)
        versions = {}
        for version in (first, second):
            stage = self.path / version
            for relative, source in FILES.items():
                target = stage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            if version == second:
                spec = stage / "package.json"
                spec.write_text(
                    spec.read_text().replace(f'"version": "{first}"', f'"version": "{second}"')
                )
            output = self.run(
                stage,
                node,
                npm,
                "pack",
                "--offline",
                "--no-update-notifier",
                "--cache",
                str(self.path / "pack-cache"),
                "--ignore-scripts",
                "--json",
                "--pack-destination",
                str(directory),
            )
            (self.path / f"pack-{version}.json").write_text(output)
            (report,) = json.loads(output)
            assert sorted(row["path"] for row in report["files"]) == sorted(FILES)
            archive = directory / report["filename"]
            with tarfile.open(archive, "r:gz") as tar:
                assert sorted(tar.getnames()) == sorted("package/" + path for path in FILES)
                for member in tar:
                    assert member.isfile()
                    stream = tar.extractfile(member)
                    assert (
                        stream
                        and stream.read()
                        == (stage / member.name.removeprefix("package/")).read_bytes()
                    )
            integrity = (
                "sha512-" + base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()
            )
            assert report["integrity"] == integrity
            versions[version] = {
                **manifest,
                "version": version,
                "dist": {"tarball": url + archive.name, "integrity": integrity},
            }
            print(archive.name, integrity, flush=True)
        (directory / name).parent.mkdir(exist_ok=True)
        (directory / name).write_text(
            json.dumps({"name": name, "dist-tags": {"latest": first}, "versions": versions})
        )
        return name, first, second

    def check_skill(self, root: Path, revision: int) -> None:
        (skill,) = self.skills(root)
        path = Path(skill["path"]).resolve()
        assert path.is_relative_to(self.path / "cache"), path
        installed = path.parents[2]
        stage = self.path / self.versions[revision - 1]
        for relative in FILES:
            assert (installed / relative).read_bytes() == (stage / relative).read_bytes(), relative
        assert skill["content"] == path.read_text().split("---", 2)[2].strip()
