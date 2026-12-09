"""Every command and group prints its help with both -h and --help."""

import click
import pytest
from click.testing import CliRunner

from foundrytools_cli.__main__ import cli


def _walk(command: click.Command, path: list[str]) -> list[list[str]]:
    paths = [path]
    if isinstance(command, click.Group):
        for name, sub in command.commands.items():
            paths.extend(_walk(sub, [*path, name]))
    return paths


@pytest.mark.parametrize("path", _walk(cli, []), ids=lambda p: " ".join(p) or "ftcli")
@pytest.mark.parametrize("option", ["-h", "--help"])
def test_help(path: list[str], option: str) -> None:
    result = CliRunner().invoke(cli, [*path, option])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Usage:")
