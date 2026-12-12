import io
import tarfile
from dataclasses import replace
from pathlib import Path

import pytest

from research.benchmarks.corpus import Project, fingerprint, projects, unpack, verify


def test_primary_projects_have_separate_controls() -> None:
    core, holdout = projects("core"), projects("holdout")
    assert set(core + holdout) == set(projects("all"))
    for language in ("c", "csharp", "go", "rust"):
        assert sum(p.language == language for p in core) >= 3
        assert any(p.language == language for p in holdout)


def _snapshot(path: Path, name: str) -> Project:
    content = b"package example\n"
    project = replace(projects("all")[0], language="go", digest=fingerprint({"main.go": content}))
    with tarfile.open(path, "w:gz", pax_headers={"comment": project.revision}) as archive:
        source = tarfile.TarInfo(name)
        source.size = len(content)
        archive.addfile(source, io.BytesIO(content))
        link = tarfile.TarInfo("top/link.go")
        link.type = tarfile.SYMTYPE
        link.linkname = "../outside.go"
        archive.addfile(link)
    return project


def test_snapshot_is_checked_before_and_after_unpack(tmp_path: Path) -> None:
    archive, root = tmp_path / "input.tgz", tmp_path / "snapshot"
    project = _snapshot(archive, "top/main.go")
    for wrong in (replace(project, revision="a" * 40), replace(project, digest="0" * 64)):
        with pytest.raises(ValueError):
            unpack(archive, root, wrong)
        assert not root.exists()
    unpack(archive, root, project)
    assert verify(root, project) == 1
    (root / "main.go").write_bytes(b"edited")
    with pytest.raises(ValueError, match="modified"):
        verify(root, project)


def test_archive_rejects_parent_paths(tmp_path: Path) -> None:
    archive = tmp_path / "input.tgz"
    project = _snapshot(archive, "top/../main.go")
    with pytest.raises(ValueError, match="Unsafe archive path"):
        unpack(archive, tmp_path / "snapshot", project)
