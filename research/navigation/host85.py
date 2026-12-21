"""Check a private Go helper directory before using its host-selected SDK."""

import json
import os
import subprocess
from pathlib import Path

RECORD = Path("goroot")


def bound_info(root: Path, helper: Path) -> tuple[Path, dict[str, str]]:
    folder = helper.parent
    record = folder / RECORD
    if record.is_symlink() or not record.is_file() or record.stat().st_nlink != 1:
        raise ValueError("Missing or linked Go SDK record")
    sdk = Path(record.read_text())
    if not sdk.is_absolute() or sdk.is_relative_to(root) or root.is_relative_to(sdk):
        raise ValueError("Expected external Go SDK")
    go = sdk / "bin/go"
    if go.resolve(strict=True) != go or not go.is_file() or go.stat().st_nlink != 1:
        raise ValueError("Expected a canonical Go executable")
    env = dict(
        os.environ,
        GOROOT=str(sdk),
        GOENV="off",
        GOFLAGS="",
        GOWORK="off",
        GOTOOLCHAIN="local",
        GOPROXY="off",
        GOSUMDB="off",
    )
    raw = subprocess.check_output(
        [go, "env", "-json", "GOHOSTOS", "GOHOSTARCH", "GOVERSION"],
        cwd=folder,
        env=env,
        timeout=2,
        stderr=subprocess.DEVNULL,
    )
    target = json.loads(raw)
    match target:
        case {"GOHOSTOS": str(system), "GOHOSTARCH": str(arch), "GOVERSION": str(version)}:
            expected = dict(GOOS=system, GOARCH=arch, Compiler=version, Protocol="synapse-go/1")
        case _:
            raise ValueError("Incomplete Go SDK identity")
    info = subprocess.check_output([helper, "--info"], cwd=folder, env=env, timeout=2)
    if json.loads(info) != expected:
        raise ValueError("Go SDK and helper disagree")
    compiler = sdk / "pkg/tool" / f"{system}_{arch}/compile"
    runtime = sdk / "src/runtime"
    if (
        compiler.resolve(strict=True) != compiler
        or not compiler.is_file()
        or not os.access(compiler, os.X_OK)
        or runtime.resolve(strict=True) != runtime
        or not runtime.is_dir()
    ):
        raise ValueError("Incomplete Go SDK")
    return sdk, expected
