"""CLI approval is explicit and scoped to the existing host contract."""

from unittest.mock import patch

import pytest

from synapse.cli.main import main
from synapse.mcp.profiles import ToolProfile

PAIR = ("go.mod", "tsconfig.json")


@pytest.mark.parametrize("names", [(), PAIR, PAIR[::-1]])
def test_serve_approval(names: tuple[str, ...]) -> None:
    flags = [arg for name in names for arg in ("--approve-manifest", name)]
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        assert main(["serve", "--workspace", ".", "--profile", "full", *flags]) == 0
        run.assert_called_once_with(
            workspace_path=".",
            profile=ToolProfile.FULL,
            available_update=None,
            approved_manifests=PAIR if names else None,
        )


@pytest.mark.parametrize(
    "names",
    [
        ("go.mod",),
        ("tsconfig.json", "tsconfig.json"),
        (*PAIR, "go.mod"),
        ("../go.mod", "tsconfig.json"),
        ("go.mod", "Cargo.toml"),
    ],
)
def test_invalid_approval_never_starts_stdio(
    names: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    flags = [arg for name in names for arg in ("--approve-manifest", name)]
    with patch("synapse.cli.main.run") as run:
        assert main(["serve", *flags]) == 2
        run.assert_not_called()
    output = capsys.readouterr()
    assert "--approve-manifest" in output.err and not output.out
