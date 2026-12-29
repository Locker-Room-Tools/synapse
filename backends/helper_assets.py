"""Build or verify a native helper set. Verification never executes an asset."""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

RIDS = {"darwin-arm64": "osx-arm64", "linux-amd64": "linux-x64", "windows-amd64": "win-x64"}
GO = {
    "Compiler": "go1.26.2",
    "Protocol": "synapse-go/1",
    "Workspace": True,
}
ENTRY = "RoslynProject.dll"
HOST = "BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll"


def fingerprint(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Expected nonempty regular file: {path}")
    with path.open("rb") as stream:
        return {
            "size": path.stat().st_size,
            "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
        }


def pack(root: Path, output: Path) -> dict[str, Any]:
    files = {}
    with ZipFile(output, "x", ZIP_DEFLATED) as archive:
        for path in sorted(root.rglob("*")):
            if path.is_dir() and not path.is_symlink():
                continue
            name = path.relative_to(root).as_posix()
            files[name] = fingerprint(path)
            # Keep wheel pins independent of checkout timestamps and umask.
            member = ZipInfo(name)
            member.create_system = 3
            member.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(member, path.read_bytes(), compress_type=ZIP_DEFLATED)
    return files


def unpack(source: Path, files: dict[str, Any], target: Path) -> None:
    target.mkdir(mode=0o700)
    with ZipFile(source) as archive:
        names = archive.namelist()
        if set(names) != files.keys() or len(set(n.lower() for n in names)) != len(names):
            raise ValueError("Duplicate or mismatched ZIP inventory")
        for item in archive.infolist():
            name = item.filename
            if (
                name != item.orig_filename
                or not stat.S_ISREG(item.external_attr >> 16)
                or not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", p) for p in name.split("/"))
                or item.file_size != files[name]["size"]
            ):
                raise ValueError(f"Unsafe or invalid ZIP member: {name}")
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as src, path.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if fingerprint(path) != files[name]:
                raise ValueError(f"Invalid digest: {name}")


def notices(work: Path) -> None:
    root = work / "notices"
    shutil.copyfile(Path(__file__).resolve().parents[1] / "LICENSE", root / "Synapse-LICENSE")
    packages = json.loads((work / "roslyn-project/packages.lock.json").read_bytes())
    for name, spec in packages["dependencies"]["net11.0"].items():
        package = Path(os.environ["NUGET_PACKAGES"]) / name.lower() / spec["resolved"]
        for path in package.rglob("*"):
            if path.is_file() and (
                path.suffix == ".nuspec"
                or "notice" in path.name.lower()
                or "license" in path.name.lower()
            ):
                dest = root / name / path.relative_to(package)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)


def process(
    assets: Path, tag: str, commit: str, work: Path, *, target: str, digest: str | None
) -> None:
    if not re.fullmatch(r"v[0-9][0-9a-z.]*", tag) or not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Invalid source identity")
    version = tag[1:]
    rid = RIDS[target]
    goos, goarch = target.split("-")
    identity = {**GO, "GOOS": goos, "GOARCH": goarch}
    # Preserve the original macOS release filenames.
    suffix = "" if target == "darwin-arm64" else f"-{target}"
    manifest = assets / f"synapse-helpers-{version}{suffix}.json"
    extension = ".exe" if goos == "windows" else ""
    executable = work / f"synapse-go{extension}"
    go = assets / f"synapse-go-{version}-{target}-go1.26.2{extension}"
    roslyn = assets / f"synapse-roslyn-{version}-{rid}-net11.0.zip"
    licenses = assets / f"synapse-notices-{version}{suffix}.zip"
    if digest is None:
        assets.mkdir(mode=0o700)
        shutil.copyfile(executable, go)
        go.chmod(0o755)
        release = work / "out/bin/RoslynProject/release"
        if json.loads(subprocess.check_output([go, "--info"])) != identity:
            raise ValueError("Unexpected Go helper")
        info = json.loads(subprocess.check_output(["dotnet", release / ENTRY, "--info"]))
        if info["protocol"] != "synapse-roslyn/2":
            raise ValueError("Unexpected Roslyn protocol")
        provider = info["provider"]
        files = pack(release, roslyn)
        notices(work)
        pack(work / "notices", licenses)
    else:
        raw = manifest.read_bytes()
        if manifest.is_symlink() or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Untrusted manifest")
        data = json.loads(raw)
        provider = data["csharp"]["provider"]
        files = data["csharp"]["files"]
    if not isinstance(provider, str) or not provider or not {ENTRY, HOST}.issubset(files):
        raise ValueError("Incomplete Roslyn package")
    expected = {
        "schema": 1,
        "tag": tag,
        "commit": commit,
        "wheel_version": version,
        "repository": "Locker-Room-Tools/synapse",
        "workflow": ".github/workflows/release.yml",
        "go": {"filename": go.name, **fingerprint(go), **identity},
        "csharp": {
            "filename": roslyn.name,
            **fingerprint(roslyn),
            "rid": rid,
            "tfm": "net11.0",
            "tested_sdk": "11.0.100",
            "protocol": "synapse-roslyn/2",
            "provider": provider,
            "entry": ENTRY,
            "files": files,
        },
        "notices": {"filename": licenses.name, **fingerprint(licenses)},
    }
    encoded = (json.dumps(expected, indent=2, sort_keys=True) + "\n").encode()
    if digest is None:
        manifest.write_bytes(encoded)
        print(fingerprint(manifest)["sha256"])
    else:
        if raw != encoded or set(assets.iterdir()) != {
            manifest,
            go,
            roslyn,
            licenses,
        }:
            raise ValueError("Invalid helper set")
        work.mkdir(mode=0o700)
        unpack(roslyn, files, work / "roslyn")
        shutil.copyfile(go, executable)
        if fingerprint(executable)["sha256"] != data["go"]["sha256"]:
            raise ValueError("Invalid staged Go executable")
        executable.chmod(0o755)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("build", "verify"))
    parser.add_argument("assets", type=Path)
    parser.add_argument("tag")
    parser.add_argument("commit")
    parser.add_argument("work", type=Path)
    parser.add_argument("--target", choices=RIDS, default="darwin-arm64")
    parser.add_argument("--sha256")
    args = parser.parse_args()
    if (args.operation == "verify") != (args.sha256 is not None):
        parser.error("Supply --sha256 only and always for verify")
    process(args.assets, args.tag, args.commit, args.work, target=args.target, digest=args.sha256)
