"""An invalid host record must never start a project executable."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation.host85 import RECORD, bound_info

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX host experiment")


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "relative",
        "workspace",
        "ancestor",
        "record-link",
        "record-hardlink",
        "go-link",
        "go-hardlink",
        "parent-link",
    ],
)
def test_reject_before_execution(tmp_path: Path, case: str) -> None:
    base = tmp_path.resolve()
    root = base / "project"
    local = root / "bin/go"
    local.parent.mkdir(parents=True)
    local.touch(mode=0o700)
    folder = base / "bundle"
    folder.mkdir()
    record = folder / RECORD
    sdk = base / "sdk"
    if case.startswith("record-"):
        source = root / "record"
        source.write_text(str(sdk))
        if case == "record-link":
            record.symlink_to(source)
        else:
            record.hardlink_to(source)
    elif case != "missing":
        record.write_text(
            str({"relative": Path("sdk"), "workspace": root, "ancestor": base}.get(case, sdk))
        )
    if case == "parent-link":
        sdk.symlink_to(root)
    elif case.startswith("go-"):
        go = sdk / "bin/go"
        go.parent.mkdir(parents=True)
        if case == "go-link":
            go.symlink_to(local)
        else:
            go.hardlink_to(local)
    with patch("subprocess.check_output") as run:
        with pytest.raises(ValueError):
            bound_info(root, folder / "synapse-go")
        run.assert_not_called()
