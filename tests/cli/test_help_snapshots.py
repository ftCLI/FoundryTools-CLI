"""
The ``--help`` output of the commands generated from the operations catalog must not change while
commands move to it. Run with ``UPDATE_SNAPSHOTS=1`` to rewrite the snapshots after an intended
change.
"""

import os
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from foundrytools_cli.__main__ import cli

SNAPSHOTS = Path(__file__).parent / "snapshots" / "help"
GROUPS = ("fix", "font", "hhea", "name", "os2", "otf", "post", "ttf")


def _commands() -> list[tuple[str, ...]]:
    commands: list[tuple[str, ...]] = []
    for group_name in GROUPS:
        group = cli.commands[group_name]
        assert isinstance(group, click.Group)
        commands.append((group_name,))
        commands.extend((group_name, name) for name in sorted(group.commands))
    return commands


def _normalize(text: str) -> str:
    # Trailing spaces are removed by the pre-commit hooks: they are not compared.
    return "\n".join(line.rstrip() for line in text.splitlines()) + "\n"


@pytest.mark.parametrize("command", _commands(), ids=" ".join)
def test_help_snapshot(command: tuple[str, ...]) -> None:
    result = CliRunner().invoke(cli, [*command, "--help"], terminal_width=100)
    assert result.exit_code == 0, result.output
    output = _normalize(result.output)
    snapshot = SNAPSHOTS / ("_".join(command) + ".txt")
    if os.environ.get("UPDATE_SNAPSHOTS"):
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text(output, encoding="utf-8")
    assert snapshot.exists(), f"Missing snapshot {snapshot.name}: run with UPDATE_SNAPSHOTS=1"
    assert output == snapshot.read_text(encoding="utf-8")
