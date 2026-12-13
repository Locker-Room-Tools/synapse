"""Tests for workspace crawling and hashing."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from synapse.core.config import (
    config_file_path,
    project_config_path,
    write_global_ignored_directories,
    write_project_ignored_directories,
)
from synapse.core.indexing.crawler import hash_file, iter_source_entries, iter_source_files
from synapse.core.watch.events import EventNormalizer


def test_linked_checkout_is_an_independent_workspace(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init")
    source = tmp_path / "module.py"
    source.write_text("pass\n", encoding="utf-8")
    git("add", "module.py")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "fixture",
    )
    ordinary = tmp_path / "worktrees"
    nested = ordinary / "candidate"
    git("worktree", "add", "--detach", str(nested))
    helper = ordinary / "helper.py"
    helper.touch()

    assert set(iter_source_files(tmp_path)) == {source, helper}
    assert list(iter_source_files(nested)) == [nested / "module.py"]
    assert list(iter_source_files(tmp_path, path_scope="worktrees")) == [helper]
    assert list(iter_source_files(tmp_path, path_scope="worktrees/candidate")) == []

    git("worktree", "remove", str(nested))
    nested.mkdir()
    replacement = nested / "replacement.py"
    replacement.touch()
    assert set(iter_source_files(tmp_path)) == {source, helper, replacement}


def test_gitfile_without_worktree_metadata_keeps_sources(tmp_path: Path) -> None:
    directory = tmp_path / "submodule"
    directory.mkdir()
    admin = tmp_path / ".git" / "modules" / "submodule"
    admin.mkdir(parents=True)
    (directory / ".git").write_text("gitdir: ../.git/modules/submodule\n", encoding="utf-8")
    source = directory / "entry.py"
    source.touch()

    assert list(iter_source_files(tmp_path)) == [source]


def test_iter_source_files_skips_ignored_directories(tmp_path: Path) -> None:
    """The crawler yields only supported files outside ignored directories."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "pkg" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (tmp_path / "pkg" / "lib.cs").write_text("class Program {}\n", encoding="utf-8")
    (tmp_path / "pkg" / "notes.txt").write_text("ignored\n", encoding="utf-8")
    (tmp_path / ".git" / "hidden.py").write_text("print('nope')\n", encoding="utf-8")
    (tmp_path / "node_modules" / "vendor.py").write_text("print('nope')\n", encoding="utf-8")

    files = list(iter_source_files(tmp_path))

    assert files == [tmp_path / "pkg" / "app.py", tmp_path / "pkg" / "lib.cs"]


def test_scope_prunes_unrelated_and_ignored_paths(tmp_path: Path) -> None:
    for name in ("pkg", "pkg/ignored", "pkg-extra"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "app.py").touch()
    (tmp_path / ".synapseignore").write_text("pkg/ignored/\n", encoding="utf-8")
    (tmp_path / "outside.py").touch()

    expected = [tmp_path / "pkg" / "app.py"]
    assert list(iter_source_files(tmp_path, path_scope="pkg")) == expected
    assert list(iter_source_files(tmp_path, path_scope="pkg/app.py")) == expected
    assert list(iter_source_files(tmp_path, path_scope="pkg/ignored")) == []
    assert list(iter_source_files(tmp_path, path_scope="../")) == []


def test_venv_package_and_environment_in_crawl_and_watch(tmp_path: Path) -> None:
    package = tmp_path / "Lib" / "venv" / "__init__.py"
    installed = tmp_path / "venv" / "lib" / "installed.py"
    for source in (package, installed):
        source.parent.mkdir(parents=True)
        source.touch()
    (tmp_path / "venv" / "pyvenv.cfg").touch()

    assert list(iter_source_files(tmp_path)) == [package]
    watch = EventNormalizer(tmp_path)
    assert watch.normalize_path(package) == "Lib/venv/__init__.py"
    assert watch.normalize_path(installed) is None

    (tmp_path / ".synapseignore").write_text("Lib/venv/\n!/venv/\n", encoding="utf-8")
    assert list(iter_source_files(tmp_path)) == [installed]
    watch = EventNormalizer(tmp_path)
    assert watch.normalize_path(package) is None
    assert watch.normalize_path(installed) == "venv/lib/installed.py"


def test_hash_file_returns_stable_sha256_digest(tmp_path: Path) -> None:
    """File hashing uses deterministic SHA-256 digests."""
    file_path = tmp_path / "sample.py"
    file_path.write_text("print('synapse')\n", encoding="utf-8")

    assert hash_file(file_path) == hashlib.sha256(file_path.read_bytes()).hexdigest()


def test_iter_source_files_skips_user_configured_directories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """User config entries extend the crawler ignore list."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    config_path = config_file_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps({"ignored_directories": ["generated"]}),
        encoding="utf-8",
    )
    (tmp_path / "generated").mkdir()
    (tmp_path / "pkg").mkdir()
    (tmp_path / "generated" / "skip.py").write_text("print('nope')\n", encoding="utf-8")
    (tmp_path / "pkg" / "keep.py").write_text("print('ok')\n", encoding="utf-8")

    assert list(iter_source_files(tmp_path)) == [tmp_path / "pkg" / "keep.py"]


def test_iter_source_files_anchors_relative_path_entries_to_the_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A multi-segment entry prunes only the matching path under the workspace root."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    write_project_ignored_directories(tmp_path, {"src/generated"})
    nested_generated = tmp_path / "pkg" / "src" / "generated"
    nested_generated.mkdir(parents=True)
    (tmp_path / "src" / "generated").mkdir(parents=True)
    (tmp_path / "src" / "generated" / "skip.py").write_text("print('no')\n", encoding="utf-8")
    keep_file = nested_generated / "keep.py"
    keep_file.write_text("print('ok')\n", encoding="utf-8")

    assert list(iter_source_files(tmp_path)) == [keep_file]


def test_iter_source_files_anchors_leading_slash_entries_to_the_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """'/artifacts' prunes the top-level directory while nested ones stay indexed."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    write_project_ignored_directories(tmp_path, {"/artifacts"})
    (tmp_path / "artifacts").mkdir()
    nested_artifacts = tmp_path / "pkg" / "artifacts"
    nested_artifacts.mkdir(parents=True)
    (tmp_path / "artifacts" / "skip.py").write_text("print('no')\n", encoding="utf-8")
    keep_file = nested_artifacts / "keep.py"
    keep_file.write_text("print('ok')\n", encoding="utf-8")

    assert list(iter_source_files(tmp_path)) == [keep_file]


def test_iter_source_files_unions_project_and_global_layers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Project entries add to global ones rather than replacing them."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    write_global_ignored_directories({"cache"})
    write_project_ignored_directories(tmp_path, {"generated"})
    for name in ("cache", "generated", "pkg"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "file.py").write_text("print('x')\n", encoding="utf-8")

    assert list(iter_source_files(tmp_path)) == [tmp_path / "pkg" / "file.py"]


def test_iter_source_files_warns_and_uses_defaults_when_project_config_is_invalid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A broken project config degrades to defaults instead of failing the crawl."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    project_path = project_config_path(tmp_path)
    project_path.parent.mkdir(parents=True, exist_ok=True)
    project_path.write_text("{invalid}\n", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / "pkg").mkdir()
    (tmp_path / ".git" / "hidden.py").write_text("print('no')\n", encoding="utf-8")
    keep_file = tmp_path / "pkg" / "keep.py"
    keep_file.write_text("print('ok')\n", encoding="utf-8")

    with pytest.warns(UserWarning, match="Failed to load project config"):
        files = list(iter_source_files(tmp_path))

    assert files == [keep_file]


def test_iter_source_files_reloads_user_config_between_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Crawler config changes are picked up on the next indexing pass."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    config_path = config_file_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "generated").mkdir()
    (tmp_path / "pkg").mkdir()
    generated_file = tmp_path / "generated" / "skip.py"
    keep_file = tmp_path / "pkg" / "keep.py"
    generated_file.write_text("print('later')\n", encoding="utf-8")
    keep_file.write_text("print('ok')\n", encoding="utf-8")

    assert list(iter_source_files(tmp_path)) == [generated_file, keep_file]

    config_path.write_text(
        json.dumps({"ignored_directories": ["generated"]}),
        encoding="utf-8",
    )

    assert list(iter_source_files(tmp_path)) == [keep_file]


def test_iter_source_files_warns_and_uses_defaults_when_config_is_invalid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invalid config falls back to the built-in ignored directory list."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    config_path = config_file_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{invalid}\n", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / "pkg").mkdir()
    hidden_file = tmp_path / ".git" / "hidden.py"
    keep_file = tmp_path / "pkg" / "keep.py"
    hidden_file.write_text("print('nope')\n", encoding="utf-8")
    keep_file.write_text("print('ok')\n", encoding="utf-8")

    with pytest.warns(UserWarning, match="Failed to load user config"):
        files = list(iter_source_files(tmp_path))

    assert files == [keep_file]


def test_iter_source_files_warns_and_uses_fallback_when_package_config_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing package config falls back to a minimal emergency list."""
    from synapse.core.config import settings as config_module

    monkeypatch.setattr(
        config_module,
        "_PACKAGE_CONFIG",
        tmp_path / "nonexistent" / "default_ignored_directories.json",
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    (tmp_path / ".git").mkdir()
    (tmp_path / "pkg").mkdir()
    hidden_file = tmp_path / ".git" / "hidden.py"
    keep_file = tmp_path / "pkg" / "keep.py"
    hidden_file.write_text("print('nope')\n", encoding="utf-8")
    keep_file.write_text("print('ok')\n", encoding="utf-8")

    with pytest.warns(UserWarning, match="Failed to load package config"):
        files = list(iter_source_files(tmp_path))

    assert files == [keep_file]


def test_iter_source_files_does_not_follow_directory_symlinks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Symlinked directories (including cycles) are never traversed."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    package_dir = tmp_path / "pkg"
    package_dir.mkdir()
    keep_file = package_dir / "keep.py"
    keep_file.write_text("print('ok')\n", encoding="utf-8")
    try:
        (package_dir / "loop").symlink_to(tmp_path, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlinks unavailable: {exc}")

    files = list(iter_source_files(tmp_path))

    assert files == [keep_file]


def test_iter_source_files_yields_dangling_file_symlinks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dangling file symlinks are yielded; indexing handles the read failure."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    try:
        (tmp_path / "dangling.py").symlink_to(tmp_path / "missing-target.py")
    except OSError as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")

    files = list(iter_source_files(tmp_path))

    assert [path.name for path in files] == ["dangling.py"]


def test_iter_source_files_applies_file_patterns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A glob excludes matching files while their siblings stay indexed."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    (tmp_path / ".synapseignore").write_text("*.min.js\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.min.js").write_text("var a=1\n", encoding="utf-8")
    keep_file = tmp_path / "src" / "app.js"
    keep_file.write_text("var b=2\n", encoding="utf-8")

    assert list(iter_source_files(tmp_path)) == [keep_file]


def test_iter_source_files_honors_negation_within_a_visited_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A later '!' rule re-includes one file that an earlier glob excluded."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    (tmp_path / ".synapseignore").write_text(
        "src/vendor/*.js\n!src/vendor/keep.js\n", encoding="utf-8"
    )
    vendor = tmp_path / "src" / "vendor"
    vendor.mkdir(parents=True)
    (vendor / "bundle.js").write_text("var a=1\n", encoding="utf-8")
    keep_file = vendor / "keep.js"
    keep_file.write_text("var b=2\n", encoding="utf-8")

    assert list(iter_source_files(tmp_path)) == [keep_file]


def test_iter_source_files_keeps_a_file_named_like_an_ignored_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The built-in 'build' entry is directory-only, so a file named build.py survives."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "skip.py").write_text("print('no')\n", encoding="utf-8")
    keep_file = tmp_path / "build.py"
    keep_file.write_text("print('ok')\n", encoding="utf-8")

    assert list(iter_source_files(tmp_path)) == [keep_file]


def test_crawl_carries_relative_paths_and_detected_languages(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    folder = root / "layer" / "nested"
    folder.mkdir(parents=True)
    source = folder / "module.py"
    source.touch()
    (folder / "plain.txt").touch()
    (root / "outside.go").touch()
    assert list(iter_source_entries(root / "layer" / "..", path_scope="layer/nested")) == [
        (source, "layer/nested/module.py", "python"),
    ]
