"""Build an OpenCode tarball from this checkout without network access."""

import argparse
import json
import runpy
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parents[1]
SKILL = Path("skills/synapse-code-context")


def pack(destination: Path, *, public: bool = False) -> Path:
    manifest = json.loads((SOURCE / "package.json").read_bytes())
    if manifest.get("name") != "@locker-room-tools/synapse-opencode":
        raise SystemExit("Expected the Locker Room Tools npm package")
    if manifest.get("private") is not True:
        raise SystemExit("Local builds require a private package")
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        for name in ("package.json", "index.js", "engine.py", "README.md"):
            shutil.copyfile(SOURCE / name, stage / name)
        if public:
            del manifest["private"]
            (stage / "package.json").write_text(json.dumps(manifest, indent=2) + "\n")
        for name in ("bootstrap.py", "requirements.txt"):
            shutil.copyfile(ROOT / "plugins/synapse" / name, stage / name)
        shutil.copyfile(ROOT / "LICENSE", stage / "LICENSE")
        for name in ("SKILL.md", "agents/openai.yaml", "references/evidence-semantics.md"):
            target = stage / SKILL / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / "src/synapse" / SKILL / name, target)
        runpy.run_path(str(stage / "bootstrap.py"))["minimum"]()
        expected = sorted(
            "package/" + path.relative_to(stage).as_posix()
            for path in stage.rglob("*")
            if path.is_file()
        )
        subprocess.run(
            [
                "npm",
                "pack",
                "--offline",
                "--ignore-scripts",
                "--no-update-notifier",
                "--cache",
                str(stage / ".npm"),
                "--silent",
            ],
            cwd=stage,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        (packed,) = stage.glob("*.tgz")
        with tarfile.open(packed, "r:gz") as tar:
            if sorted(tar.getnames()) != expected or not all(item.isfile() for item in tar):
                raise SystemExit("Unexpected OpenCode package contents")
        archive = destination / packed.name
        with archive.open("xb") as output:
            output.write(packed.read_bytes())
        return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--public", action="store_true", help="Omit private in the archive only")
    args = parser.parse_args()
    print(pack(args.destination, public=args.public))
