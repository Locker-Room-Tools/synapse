"""Single-writer experiment for an approved Go executable in a private host store."""

import hashlib
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation.host57 import external
from research.navigation.host60 import activate, inventory, selected
from research.navigation.host85 import RECORD, bound_info
from research.navigation.slots86 import valid_slot

HELPER = Path("synapse-go")


def install(
    root: Path,
    store: Path,
    slot: str,
    artifact: Path,
    digest: bytes,
    host: dict[str, str],
    *,
    sdk: Path | None = None,
) -> Path:
    """Publish a complete slot once. Reuse an occupied slot only for identical content."""
    root = root.resolve(strict=True)
    extended = sdk is not None
    if (
        not valid_slot(slot, extended=extended)
        or store.resolve() != store
        or store.is_relative_to(root)
        or root.is_relative_to(store)
    ):
        raise ValueError("Invalid host destination")
    folder = store / slot
    current = selected(store, extended=extended)
    if current is None and (store / "active").exists(follow_symlinks=False):
        raise ValueError("Invalid active selection")
    expected = {HELPER: (stat.S_IFREG | 0o500, digest)}

    if sdk is not None:
        expected[RECORD] = (stat.S_IFREG | 0o400, hashlib.sha256(str(sdk).encode()).digest())

    def validate(directory: Path) -> None:
        binary = directory / HELPER
        if (
            directory.resolve(strict=True) != directory
            or set(directory.iterdir()) != {directory / path for path in expected}
            or not external(binary, root)
            or binary.stat().st_nlink != 1
            or inventory(directory) != expected
        ):
            raise ValueError("Unexpected helper contents")
        env = None
        if sdk is None:
            info = json.loads(subprocess.check_output([binary, "--info"], cwd=directory, timeout=2))
        else:
            approved, info = bound_info(root, binary)
            env = dict(os.environ, GOROOT=str(approved))
        if info != {**host, "Protocol": "synapse-go/1"}:
            raise ValueError("Incompatible Go helper")
        # A trimmed Go binary can report the right version but fail to locate the SDK.
        with TemporaryDirectory(dir=store) as tmp:
            probe = Path(tmp)
            (probe / "go.mod").write_text("module example.local/check\n\ngo 1.23\n")
            (probe / "probe.go").write_text("package check\nfunc Leaf() int { return 1 }\n")
            request = json.dumps({"Root": tmp, "Build": {**host, "Tags": []}})
            raw = subprocess.check_output(
                [binary, "--describe"], input=request.encode(), cwd=directory, timeout=30, env=env
            )
            match json.loads(raw):
                case {"Packages": {"example.local/check": {"Files": ["probe.go"]}}}:
                    return
                case _:
                    raise ValueError("Cannot load host test module")

    if folder.exists(follow_symlinks=False):
        validate(folder)
        if current == folder:
            return folder
    else:
        if not external(artifact, root) or artifact.stat().st_nlink != 1:
            raise ValueError("Invalid host artifact")
        store.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=store) as tmp:
            pending = Path(tmp) / "bundle"
            pending.mkdir()
            binary = pending / HELPER
            shutil.copyfile(artifact, binary)
            binary.chmod(0o500)
            if sdk is not None:
                (pending / RECORD).write_bytes(str(sdk).encode())
                (pending / RECORD).chmod(0o400)
            validate(pending)
            pending.rename(folder)
    if not activate(folder, expected, extended=extended):
        raise ValueError("Changed before activation")
    return folder
