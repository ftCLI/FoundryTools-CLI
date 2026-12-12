import re
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand, tag_callback
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font

cli = click.Group(help="Utilities for editing the ``GSUB`` table.")


def _tags_callback(
    ctx: click.Context, param: click.Parameter, value: tuple[str, ...]
) -> tuple[str, ...]:
    return tuple(tag_callback(ctx, param, tag) or tag for tag in value)


@cli.command("rename-feature", cls=BaseCommand)
@click.option(
    "-old",
    "--old-feature-name",
    "old_feature_names",
    required=True,
    multiple=True,
    callback=_tags_callback,
    help="""The old feature tag. Repeat the option to merge several features into the new one
    (for example ``-old smcp -old c2sc -new ss20``: applications that turn on one stylistic set
    at a time, such as Word, then get small caps from both lowercase and uppercase letters).""",
)
@click.option(
    "-new",
    "--new-feature-name",
    "new_feature_name",
    required=True,
    callback=tag_callback,
    help="The new feature tag (up to 4 ASCII characters).",
)
@click.option(
    "--copy",
    "keep_old",
    is_flag=True,
    help="""Keep the old features too, so that applications that support them can still use
    them: the new feature is a copy.""",
)
@click.option(
    "--ui-name",
    help="""The name of the new feature, shown by applications such as InDesign instead of
    "Stylistic Set N". Only for stylistic sets (``ss01``-``ss20``).""",
)
def rename_feature(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Renames GSUB features, or merges them into a new one.

    In each script and language system that has the old features, a feature with the new tag
    gets all their lookups. The ``FeatureParams`` are kept only when they are valid for the new
    tag.

    Use it to make features available in applications that do not support them: for example,
    Word does not apply ``smcp``, but applies the stylistic sets ``ss01``-``ss20``.
    """
    new_tag = str(options["new_feature_name"])
    if options.get("ui_name") and not re.fullmatch(r"ss(0[1-9]|1[0-9]|20)", new_tag):
        raise click.BadParameter(
            "a UI name can only be given to a stylistic set (ss01-ss20).", param_hint="--ui-name"
        )

    def task(
        font: Font,
        old_feature_names: tuple[str, ...],
        new_feature_name: str,
        keep_old: bool,
        ui_name: str | None,
    ) -> bool:
        if "GSUB" not in font.ttfont:
            logger.error("GSUB table not found")
            return False

        if new_feature_name in old_feature_names:
            logger.warning("The new feature tag is one of the old ones. No changes made.")
            return False

        tags = font.t_gsub.get_feature_tags()
        if new_feature_name in tags:
            logger.warning(f"Feature tag '{new_feature_name}' already exists")
            return False

        missing = [tag for tag in old_feature_names if tag not in tags]
        if len(missing) == len(old_feature_names):
            logger.warning(f"Feature not found: {', '.join(missing)}")
            return False
        if missing:
            logger.warning(f"Feature not found, skipped: {', '.join(missing)}")

        ui_name_id = None
        if ui_name:
            ui_name_id = font.t_name.add_ui_name(ui_name)
        try:
            return font.t_gsub.merge_features(
                old_feature_names, new_feature_name, keep_old=keep_old, ui_name_id=ui_name_id
            )
        except ValueError as e:
            logger.error(str(e))
            return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()
