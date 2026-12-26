import re
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand, tag_callback
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.core.tables.gsub import first_free_stylistic_set
from foundrytools_cli.lib.utils.font_finder import FinderError, FinderOptions, FontFinder

cli = click.Group(help="Utilities for editing the ``GSUB`` table.")


def _tags_callback(
    ctx: click.Context, param: click.Parameter, value: tuple[str, ...]
) -> tuple[str, ...]:
    return tuple(tag_callback(ctx, param, tag) or tag for tag in value)


def _find_free_set(input_path: Path, recursive: bool) -> str:
    """Return the first stylistic set that none of the fonts has, in ``GSUB`` or ``GPOS``."""
    used: set[str] = set()
    try:
        finder = FontFinder(input_path, options=FinderOptions(recursive=recursive))
    except FinderError as e:
        raise click.ClickException(str(e)) from e
    for font in finder.generate_fonts():
        with font:
            for table_tag in ("GSUB", "GPOS"):
                if table_tag in font.ttfont:
                    feature_list = font.ttfont[table_tag].table.FeatureList
                    records = feature_list.FeatureRecord if feature_list else ()
                    used.update(record.FeatureTag for record in records)
    tag = first_free_stylistic_set(used)
    if tag is None:
        raise click.ClickException(
            "no stylistic set (ss01-ss20) is free in all the fonts. Nothing was changed: run the "
            "command on one family at a time, or choose a tag with -new."
        )
    return tag


def _new_tag(input_path: Path, options: dict[str, Any]) -> str:
    """Return the tag given with ``-new``, or the one found by ``--free-set``."""
    if bool(options["new_feature_name"]) == options["free_set"]:
        raise click.UsageError("Give the new tag with -new, or use --free-set: one of the two.")
    if not options["free_set"]:
        return str(options["new_feature_name"])
    tag = _find_free_set(input_path, recursive=options["recursive"])
    logger.info(f"First stylistic set free in all the fonts: {tag}")
    return tag


@cli.command("copy-feature", cls=BaseCommand)
@click.option(
    "-old",
    "--old-feature-name",
    "old_feature_names",
    required=True,
    multiple=True,
    callback=_tags_callback,
    help="""The tag of the feature to copy. Repeat the option to merge several features into
    the new one (for example ``-old smcp -old c2sc -new ss20``: applications that turn on one
    stylistic set at a time, such as Word, then get small caps from both lowercase and uppercase
    letters).""",
)
@click.option(
    "-new",
    "--new-feature-name",
    "new_feature_name",
    callback=tag_callback,
    help="The new feature tag (up to 4 ASCII characters). Required without ``--free-set``.",
)
@click.option(
    "--free-set",
    is_flag=True,
    help="""Use the first stylistic set (``ss01``-``ss20``) that none of the fonts in
    ``INPUT_PATH`` has, so that it is the same in all of them.""",
)
@click.option(
    "--remove-old",
    is_flag=True,
    help="""Remove the old features: applications that support them can no longer use them, only
    the new one.""",
)
@click.option(
    "--ui-name",
    help="""The name of the new feature, shown by applications such as InDesign instead of
    "Stylistic Set N". Only for stylistic sets (``ss01``-``ss20``).""",
)
def copy_feature(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Copies GSUB features to a new tag, one or several merged into one.

    In each script and language system that has the old features, a feature with the new tag
    gets all their lookups. The old features stay, unless ``--remove-old`` is used. The
    ``FeatureParams`` are copied only when they are valid for the new tag.

    Use it to make features available in applications that do not support them: for example,
    Word does not apply ``smcp``, but applies the stylistic sets ``ss01``-``ss20``.
    """
    new_tag = _new_tag(input_path, options)
    options["new_feature_name"] = new_tag  # type: ignore[assignment]
    if options.get("ui_name") and not re.fullmatch(r"ss(0[1-9]|1[0-9]|20)", new_tag):
        raise click.BadParameter(
            "a UI name can only be given to a stylistic set (ss01-ss20).", param_hint="--ui-name"
        )

    def task(
        font: Font,
        old_feature_names: tuple[str, ...],
        new_feature_name: str,
        remove_old: bool,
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
                old_feature_names,
                new_feature_name,
                keep_old=not remove_old,
                ui_name_id=ui_name_id,
            )
        except ValueError as e:
            logger.error(str(e))
            return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()
