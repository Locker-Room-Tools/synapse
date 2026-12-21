"""An offline update must leave the previous selection usable on rejection."""

import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.host60 import inventory, selected
from research.navigation.host84 import HELPER, install

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX host experiment")
HOST = {"Compiler": "go1.26.2", "GOOS": "darwin", "GOARCH": "arm64"}


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "truncated",
        "wrong-digest",
        "checkout",
        "link",
        "linked-store",
        "unlisted",
        "partial-slot",
        "occupied",
        "bad-protocol",
        "other-arch",
        "load-gap",
    ],
)
def test_rejected_update(tmp_path: Path, case: str) -> None:
    base = tmp_path.resolve()
    root, store = base / "go", base / "managed/go"
    root.mkdir()
    one, two = store / "v1", store / "v2"
    one.mkdir(parents=True)
    (one / HELPER).write_bytes(b"running")
    (store / "active").write_text("v1")
    artifact = base / "candidate"
    artifact.write_bytes(b"approved")
    digest = hashlib.sha256(artifact.read_bytes()).digest()
    info = {"Protocol": "synapse-go/1", **HOST}
    destination, slot = store, "v2"
    if case == "missing":
        artifact.unlink()
    elif case == "truncated":
        artifact.write_bytes(b"appro")
    elif case == "wrong-digest":
        digest = bytes(32)
    elif case == "checkout":
        artifact = artifact.rename(root / "tool")
    elif case == "link":
        link = base / "link"
        link.symlink_to(artifact)
        artifact = link
    elif case == "linked-store":
        destination = base / "redirect"
        destination.symlink_to(store)
    elif case == "unlisted":
        slot = "../other"
    elif case == "partial-slot":
        two.mkdir()
    elif case == "occupied":
        two.mkdir()
        (two / HELPER).write_bytes(b"in use by another server")
        (two / HELPER).chmod(0o500)
    elif case == "bad-protocol":
        info["Protocol"] = "synapse-go/0"
    elif case == "other-arch":
        info["GOARCH"] = "amd64"
    before = inventory(store)
    with patch(
        "subprocess.check_output", side_effect=[json.dumps(info).encode(), b'{"Gap":"failed"}']
    ) as launch:
        with pytest.raises((ValueError, FileNotFoundError)):
            install(root, destination, slot, artifact, digest, HOST)
        assert launch.call_count == {"bad-protocol": 1, "other-arch": 1, "load-gap": 2}.get(case, 0)
    assert selected(store) == one and inventory(store) == before
    assert not (base / "managed/other").exists()
    assert two.exists() == (case in {"partial-slot", "occupied"})
