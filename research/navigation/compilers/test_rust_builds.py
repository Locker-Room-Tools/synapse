"""Compile one unchanged index with independent test and feature switches."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from research.navigation.compilers.cross_file import rust_sites
from research.navigation.compilers.rust_builds import audit
from synapse.core.indexing import index_workspace


def test_active_files_and_imports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rustc = shutil.which("rustc")
    if not rustc or not subprocess.check_output([rustc, "--version"]).startswith(b"rustc 1.92."):
        pytest.skip("Needs the Rust 1.92 HIR format")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    src = tmp_path / "input/control/src"
    src.mkdir(parents=True)
    (src / "lib.rs").write_text(
        "#![allow(dead_code)]\nmod prod;\n#[cfg(test)] mod mocks;\n"
        '#[cfg(test)] mod shared;\n#[path="shared.rs"] mod always;\n'
        "mod front;\nmod api;\nmod caller;\nmod shadow;\nmod reverse;\n"
    )
    (src / "prod.rs").write_text(
        "macro_rules! wrap { ($i:item) => { $i }; }\n"
        "wrap! { pub fn dispatch() {} }\nwrap! { pub fn live() {} }\n"
        "wrap! { pub fn switch() {} }\n"
    )
    (src / "mocks.rs").write_text("pub fn dispatch() {}\n")
    (src / "shared.rs").write_text("pub fn live() {}\npub fn switch() {}\n")
    (src / "front.rs").write_text(
        "#[cfg(test)] pub use crate::mocks::dispatch;\n"
        "#[cfg(not(test))] pub use crate::prod::dispatch;\n"
        '#[cfg(feature="alias")] pub use crate::always::switch;\n'
        '#[cfg(not(feature="alias"))] pub use crate::prod::switch;\n'
        "pub use crate::always::live;\n"
    )
    (src / "api.rs").write_text("pub use crate::front::{dispatch, live, switch};\n")
    (src / "caller.rs").write_text(
        "use crate::api as service;\nuse crate::api::dispatch;\n"
        "pub fn run() {\n    dispatch();\n    service::dispatch();\n"
        "    service::live();\n    service::switch();\n}\n"
    )
    (src / "shadow.rs").write_text(
        "use crate::prod::live;\npub fn direct() { live(); }\n"
        "pub fn local() { use crate::always::*; live(); }\n"
    )
    (src / "reverse.rs").write_text(
        "use crate::always::live;\npub fn direct() { live(); }\n"
        "pub fn local() { use crate::prod::*; live(); }\n"
    )
    root = shutil.copytree(src, tmp_path / "control")
    index_workspace(root, force=True)
    for name, cfg in [
        ("library", []),
        ("test", ["--cfg", "test"]),
        ("alias", ["--cfg", 'feature="alias"']),
        ("both", ["--cfg", "test", "--cfg", 'feature="alias"']),
    ]:
        command = [rustc, "--edition=2021", "--crate-type=lib", str(src / "lib.rs"), *cfg]
        deps = tmp_path / f"{name}.d"
        subprocess.run([*command, f"--emit=metadata,dep-info={deps}"], cwd=tmp_path, check=True)
        dump = tmp_path / f"{name}.hir"
        dump.write_bytes(
            subprocess.check_output(
                [*command, "-Zunpretty=hir-tree"],
                cwd=tmp_path,
                env={**os.environ, "RUSTC_BOOTSTRAP": "1"},
            )
        )
        result = audit(root, dump, deps)
        test = name in {"test", "both"}
        alias = name in {"alias", "both"}
        dispatch = ("mocks.rs", 1) if test else ("prod.rs", 2)
        assert {
            (site.file, site.line): (file, line) for site, file, line in rust_sites(root, dump)
        } == {
            ("caller.rs", 4): dispatch,
            ("caller.rs", 5): dispatch,
            ("caller.rs", 6): ("shared.rs", 1),
            ("caller.rs", 7): ("shared.rs", 2) if alias else ("prod.rs", 4),
            ("shadow.rs", 2): ("prod.rs", 3),
            ("shadow.rs", 3): ("shared.rs", 1),
            ("reverse.rs", 2): ("shared.rs", 1),
            ("reverse.rs", 3): ("prod.rs", 3),
        }
        expected = {
            "listed_agree_hit": 2 + 2 * test + alias,
            "listed_agree_miss": 1,
            "listed_conflict_miss": 1 if alias else 2,
            "listed_conflict_hit": 1,
        }
        if not test:
            expected["absent_conflict_miss"] = 2
        assert result == expected
    with pytest.raises(ValueError, match="outside build dependencies"):
        audit(root, tmp_path / "test.hir", tmp_path / "library.d")
    # A feature-only change can leave all dependency paths unchanged.
    assert audit(root, tmp_path / "alias.hir", tmp_path / "library.d") == audit(
        root, tmp_path / "alias.hir", tmp_path / "alias.d"
    )
