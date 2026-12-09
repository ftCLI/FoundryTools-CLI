from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand, ensure_at_least_one_param
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font

cli = click.Group(help="Utilities for editing the ``post`` table.")


@cli.command("set-attrs", cls=BaseCommand)
@click.option(
    "--italic-angle",
    "italic_angle",
    type=float,
    help="""Sets the `italicAngle` value.""",
)
@click.option(
    "--ul-position",
    "underline_position",
    type=int,
    help="""Sets the `underlinePosition` value.""",
)
@click.option(
    "--ul-thickness",
    "underline_thickness",
    type=click.IntRange(min=0),
    help="""Sets the `underlineThickness` value.""",
)
@click.option(
    "--fixed-pitch/--no-fixed-pitch",
    "fixed_pitch",
    is_flag=True,
    default=None,
    help="""Sets or clears the `isFixedPitch` value.""",
)
def set_attrs(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Sets miscellaneous attributes of the ``post`` table.
    """
    ensure_at_least_one_param(click.get_current_context())

    def task(
        font: Font,
        italic_angle: float | None = None,
        underline_position: int | None = None,
        underline_thickness: int | None = None,
        fixed_pitch: bool | None = None,
    ) -> bool:
        attrs = {
            "italic_angle": italic_angle,
            "underline_position": underline_position,
            "underline_thickness": underline_thickness,
            "fixed_pitch": fixed_pitch,
        }

        if all(value is None for value in attrs.values()):
            logger.error("No parameter provided")
            return False

        for attr, value in attrs.items():
            if value is not None:
                old_value = getattr(font.t_post, attr)
                logger.info(f"{attr}: {old_value} -> {value}")
                setattr(font.t_post, attr, value)

        return font.t_post.is_modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()
