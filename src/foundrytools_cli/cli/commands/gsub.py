from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand, tag_callback
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font

cli = click.Group(help="Utilities for editing the ``GSUB`` table.")


@cli.command("rename-feature", cls=BaseCommand)
@click.option(
    "-old",
    "--old-feature-name",
    "old_feature_name",
    required=True,
    callback=tag_callback,
    help="The old feature tag.",
)
@click.option(
    "-new",
    "--new-feature-name",
    "new_feature_name",
    required=True,
    callback=tag_callback,
    help="The new feature tag (up to 4 ASCII characters).",
)
def rename_feature(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Remaps the feature tags in the GSUB table.
    """

    def task(font: Font, old_feature_name: str, new_feature_name: str) -> bool:
        if "GSUB" not in font.ttfont:
            logger.error("GSUB table not found")
            return False

        if old_feature_name == new_feature_name:
            logger.warning("Old and new feature tags are the same. No changes made.")
            return False

        if new_feature_name in font.t_gsub.get_feature_tags():
            logger.warning(f"Feature tag '{new_feature_name}' already exists")
            return False

        return font.t_gsub.rename_feature(old_feature_name, new_feature_name)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()
