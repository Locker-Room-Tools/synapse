"""Exercise the private offline inventory before installing any wheels."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from research.navigation.pack91 import inventory

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX host experiment")


def test_host_inventory(tmp_path: Path) -> None:
    root = tmp_path / "inputs"
    root.mkdir()
    helper = root / "helper"
    helper.write_bytes(b"v1")
    helper.chmod(0o700)
    original = inventory(root)
    (tmp_path / "approved.json").write_text(json.dumps(original))
    check = [
        sys.executable,
        "-I",
        str(Path(__file__).with_name("pack91.py")),
        "check",
        str(tmp_path),
    ]
    subprocess.run(check, check=True)
    helper.write_bytes(b"v2")
    rejected = subprocess.run(check, capture_output=True, text=True)
    assert rejected.returncode == 1 and "Release input mismatch" in rejected.stderr
    helper.write_bytes(b"v1")
    helper.chmod(0o600)
    assert inventory(root) != original
    helper.chmod(0o700)
    other = root / "extra"
    other.touch()
    assert inventory(root) != original
    other.unlink()
    assert inventory(root) == original
    other.hardlink_to(helper)
    with pytest.raises(ValueError):
        inventory(root)
    other.unlink()
    other.symlink_to(helper)
    with pytest.raises(ValueError):
        inventory(root)
    other.unlink()
    helper.unlink()
    assert inventory(root) != original
    alias = tmp_path / "alias"
    alias.symlink_to(root)
    with pytest.raises(ValueError):
        inventory(alias)
