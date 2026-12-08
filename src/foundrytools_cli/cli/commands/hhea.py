from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand, ensure_at_least_one_param
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app.recalc_caret_offset import run as recalc_caret_offset_run

cli = click.Group(help="Utilities for editing the ``hhea`` table.")


@cli.command("set-attrs", cls=BaseCommand)
@click.option("--ascent", "ascent", type=int, help="""Sets the ``ascent`` value.""")
@click.option("--descent", "descent", type=int, help="""Sets the ``descent`` value.""")
@click.option("--line-gap", "line_gap", type=int, help="""Sets the ``lineGap`` value.""")
@click.option("--rise", "caret_slope_rise", type=int, help="""Sets the ``caretSlopeRise`` value.""")
@click.option("--run", "caret_slope_run", type=int, help="""Sets the ``caretSlopeRun`` value.""")
@click.option("--offset", "caret_offset", type=int, help="""Sets the ``caretOffset`` value.""")
def set_attrs(input_path: Path, **options: dict[str, Any]) -> None:
    """Sets miscellaneous attributes of the 'hhea' table."""
    ensure_at_least_one_param(click.get_current_context())

    def task(font: Font, **kwargs: dict[str, int]) -> bool:
        for attr, value in kwargs.items():
            if value is not None:
                try:
                    setattr(font.t_hhea, attr, value)
                except (ValueError, AttributeError) as e:
                    logger.warning(f"Error setting {attr} to {value}: {e}")
        return font.t_hhea.is_modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("recalc-caret-offset", cls=BaseCommand)
def recalc_caret_offset(input_path: Path, **options: dict[str, Any]) -> None:
    """Recalculates the ``caretOffset`` field of the ``hhea`` table."""

    def task(font: Font) -> bool:
        current_offset = font.t_hhea.caret_offset
        calculated_offset = recalc_caret_offset_run(font)
        if current_offset != calculated_offset:
            logger.info(f"Recalculated caret offset from {current_offset} to {calculated_offset}.")
        return font.t_hhea.is_modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()
