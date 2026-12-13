"""Offline compiler controls for cfg-dependent module and import names."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from research.navigation.compilers.rust_guards import audit, guards
from synapse.core.indexing import index_workspace


def test_only_literal_top_level_guards(tmp_path: Path) -> None:
    src = tmp_path / "outer.rs"
    src.write_text(
        "#[cfg(test)] mod mocks;\n"
        "#[cfg(test)] mod inline {}\n"
        "#[cfg(unix)] mod os;\n"
        "#[cfg(test)] use crate::mocks::{run as task, mock};\n"
        "#[cfg(not(test))] use crate::worker::task;\n"
        "fn local() { #[cfg(not(test))] use crate::prod::mock; }\n"
    )
    modules, pairs = guards(tmp_path, [src])
    assert modules == {"outer/mocks.rs", "outer/mocks/mod.rs"}
    assert pairs == {("outer.rs", "task")}


def test_rustc_build_and_path_alias_controls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rustc = shutil.which("rustc")
    if not rustc or not subprocess.check_output([rustc, "--version"]).startswith(b"rustc 1.92."):
        pytest.skip("Needs the Rust 1.92 HIR format")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    src = tmp_path / "input/control/src"
    src.mkdir(parents=True)
    (src / "lib.rs").write_text(
        "#![allow(dead_code)]\nmod prod;\n#[cfg(test)] mod mocks;\n"
        "mod caller;\nmod helper;\nmod other;\n#[cfg(test)] mod also_mock;\n"
        '#[path="also_mock.rs"] mod always;\n'
    )
    wrap = "macro_rules! wrap { ($i:item) => { $i }; }\n"
    (src / "prod.rs").write_text(
        wrap + "wrap! { pub fn dispatch() {} }\nwrap! { pub fn local() {} }\n"
    )
    (src / "other.rs").write_text(
        wrap + "wrap! { pub fn stable() {} }\nwrap! { pub fn live() {} }\n"
    )
    (src / "helper.rs").write_text("pub fn stable() {}\npub struct X { pub local: usize }\n")
    (src / "mocks.rs").write_text("pub fn dispatch() {}\npub fn always_test() {}\n")
    (src / "also_mock.rs").write_text("pub fn live() {}\n")
    (src / "caller.rs").write_text(
        "#[cfg(test)] use crate::mocks::{dispatch, always_test};\n"
        "#[cfg(not(test))] use crate::prod::dispatch;\n"
        "pub fn run() {\n    dispatch();\n    crate::prod::local();\n"
        "    crate::helper::stable();\n    #[cfg(test)] always_test();\n}\n"
        "pub fn check_alias() { crate::always::live(); }\n"
    )
    root = shutil.copytree(src, tmp_path / "control")
    index_workspace(root, force=True)
    for flags, expected in [
        ([], {"paired_miss": 1, "other": 1, "keep_hit": 1, "module_hit": 1}),
        (["--cfg", "test"], {"paired_hit": 1, "other": 1, "keep_hit": 2, "module_hit": 1}),
    ]:
        command = [rustc, "--edition=2021", "--crate-type=lib", str(src / "lib.rs"), *flags]
        subprocess.run(command, cwd=tmp_path, check=True)
        dump = tmp_path / "build.hir"
        dump.write_bytes(
            subprocess.check_output(
                [*command, "-Zunpretty=hir-tree"],
                cwd=tmp_path,
                env={**os.environ, "RUSTC_BOOTSTRAP": "1"},
            )
        )
        assert audit(root, dump) == expected
