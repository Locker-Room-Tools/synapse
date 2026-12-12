"""Fetch the pinned benchmark inputs explicitly. Indexing never invokes this module's CLI."""

import argparse
import hashlib
import re
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

from synapse.core.languages import LANGUAGES, detect_language

MANIFEST = Path(__file__).with_name("projects.tsv")
MAX_FILES = 48
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_FILE = 128 * 1024
SUITES = ("core", "holdout", "all")


@dataclass(frozen=True, slots=True)
class Project:
    language: str
    suite: str
    repo: str
    revision: str
    digest: str

    @property
    def key(self) -> str:
        return self.repo.replace("/", "--")


def projects(suite: str, manifest: Path = MANIFEST) -> list[Project]:
    rows = []
    seen: set[str] = set()
    for line in manifest.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        p = Project(*line.split("\t"))
        if (
            p.language not in LANGUAGES
            or p.suite not in SUITES[:-1]
            or not re.fullmatch(r"[\w-]+/[\w.-]+", p.repo, re.ASCII)
            or p.repo.split("/")[1].startswith(".")
            or not re.fullmatch("[a-f0-9]{40}", p.revision)
            or not re.fullmatch("[a-f0-9]{64}", p.digest)
            or p.key.lower() in seen
        ):
            raise ValueError(f"Invalid or duplicate project: {p.repo}")
        seen.add(p.key.lower())
        if suite in ("all", p.suite):
            rows.append(p)
    if not rows:
        raise ValueError(f"No projects for {suite}")
    return rows


def sample(archive: Path, project: Project) -> dict[str, bytes]:
    """Accept only regular source files. Ignore links, metadata and archive permissions."""
    selected: dict[tuple[bool, bytes, str], bytes] = {}
    seen: set[str] = set()
    with tarfile.open(archive, "r:gz") as tar:
        if tar.pax_headers.get("comment") != project.revision:
            raise ValueError(f"Unexpected revision for {project.repo}")
        for member in tar:
            if member.offset_data + member.size > 512 * 1024 * 1024:
                raise ValueError("Unpacked archive too large")
            if not member.isreg() or not 0 < member.size <= MAX_FILE:
                continue
            parts = member.name.split("/")
            if len(parts) < 2 or any(x in ("", ".", "..") or "\\" in x or ":" in x for x in parts):
                raise ValueError(f"Unsafe archive path: {member.name!r}")
            path = Path(*parts[1:])
            if detect_language(path) != project.language or any(
                x.startswith(".") or x in {"vendor", "node_modules", "dist", "build", "target"}
                for x in path.parts
            ):
                continue
            name = path.as_posix()
            if name.casefold() in seen:
                raise ValueError(f"Path collision: {name}")
            seen.add(name.casefold())
            test = any(x.lower() in {"test", "tests", "testdata", "fixtures"} for x in path.parts)
            key = (
                test or path.name.endswith("_test.go"),
                hashlib.sha256(name.encode()).digest(),
                name,
            )
            if len(selected) == MAX_FILES and key > max(selected):
                continue
            file = tar.extractfile(member)
            if file is None:
                raise ValueError(f"Unreadable source: {name}")
            with file:
                selected[key] = file.read()
            if len(selected) > MAX_FILES:
                del selected[max(selected)]
    if not selected:
        raise ValueError(f"No {project.language} sources in {project.repo}")
    return {key[2]: data for key, data in selected.items()}


def fingerprint(files: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode() + b"\0" + hashlib.sha256(files[name]).digest())
    return digest.hexdigest()


def verify(root: Path, project: Project) -> int:
    files = {}
    for path in root.rglob("*"):
        if path.is_symlink() or root.is_symlink():
            raise ValueError(f"Unexpected link: {path}")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = path.read_bytes()
    if not files or fingerprint(files) != project.digest:
        raise ValueError(f"Missing or modified snapshot: {root}")
    return len(files)


def unpack(archive: Path, root: Path, project: Project) -> None:
    files = sample(archive, project)
    if fingerprint(files) != project.digest:
        raise ValueError(f"Snapshot digest mismatch: {project.repo}")
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        staging = Path(temp) / "tree"
        for name, data in files.items():
            dest = staging / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        staging.rename(root)


def fetch(directory: Path, project: Project) -> None:
    root = directory / project.key
    if root.exists():
        verify(root, project)
        return
    directory.mkdir(parents=True, exist_ok=True)
    url = f"https://codeload.github.com/{project.repo}/tar.gz/{project.revision}"
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / "source.tar.gz"
        with urlopen(url, timeout=60) as response, archive.open("wb") as file:
            while chunk := response.read(1024 * 128):
                if file.tell() + len(chunk) > MAX_ARCHIVE:
                    raise ValueError(f"Archive too large: {project.repo}")
                file.write(chunk)
        unpack(archive, root, project)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--suite", choices=SUITES, required=True)
    args = cli.parse_args()
    for project in projects(args.suite):
        print(f"Preparing {project.repo}", flush=True)
        fetch(args.directory, project)
