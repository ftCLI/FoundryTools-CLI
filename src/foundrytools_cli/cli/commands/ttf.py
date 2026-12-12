from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app.ttf_autohint import run as ttf_autohint
from foundrytools_cli.lib.app.ttf_dehint import run as ttf_dehint

cli = click.Group(help="Utilities for editing OpenType-TT fonts.")


@cli.command("autohint", cls=BaseCommand, dry_run=False)
def autohint(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Auto-hints the given TrueType fonts using ttfautohint-py.
    """

    runner = TaskRunner(input_path=input_path, task=ttf_autohint, **options)
    runner.filter.filter_out_ps = True
    runner.run()


@cli.command("dehint", cls=BaseCommand, dry_run=False)
def dehint(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Removes hinting from the given TrueType fonts.

    The ``gasp`` table is set to one range for all sizes with value 0x0F, the value for unhinted
    fonts.
    """

    runner = TaskRunner(input_path=input_path, task=ttf_dehint, **options)
    runner.filter.filter_out_ps = True
    runner.run()


@cli.command("decompose", cls=BaseCommand, dry_run=False)
def decompose(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Decomposes the composite glyphs of the given TrueType fonts.

    Variable fonts are skipped: decomposing would leave the ``gvar`` deltas of the composite
    glyphs out of step with their new outlines. Use ``ftcli fix nested-components`` to remove
    nested components from a variable font instead.
    """

    def task(font: Font) -> bool:
        result = font.t_glyf.decompose_all()
        if result:
            logger.opt(colors=True).info(f"Decomposed glyphs: <lc>{', '.join(list(result))}</lc>")
            return True
        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_ps = True
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("scale-upm", cls=BaseCommand, dry_run=False)
@click.option(
    "-upm",
    "--target-upm",
    type=click.IntRange(min=16, max=16384),
    required=True,
    help="The target UPM value to scale the fonts to.",
)
def scale_upm(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Scales the given TrueType fonts to the specified UPM.
    """

    def task(font: Font, target_upm: int) -> bool:
        if not font.scale_upm(target_upm=target_upm):
            logger.info(f"The font already has {target_upm} units per em")
            return False
        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_ps = True
    runner.run()
