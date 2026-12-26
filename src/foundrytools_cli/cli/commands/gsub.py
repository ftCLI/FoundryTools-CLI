import re
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand, make_options, tag_callback
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.batch import SaveOptions
from foundrytools_cli.lib.core.tables.gsub import first_free_stylistic_set
from foundrytools_cli.lib.utils.font_finder import FinderError, FinderOptions, FontFinder
from foundrytools_cli.lib.variants import (
    append_family_suffix,
    has_reserved_font_name,
    remove_features,
    save_variant,
    unfreezable_lookups,
)
from foundrytools_cli.lib.variants import freeze_features as freeze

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


_VARIANT_OPTIONS = [
    click.option(
        "--keep-glyphs",
        is_flag=True,
        help="Keep the glyphs that no character and no feature reaches any more.",
    ),
]


def _save_variant(font: Font, options: SaveOptions, suffix: str) -> None:
    out_file = save_variant(font, options, suffix)
    if options.dry_run:
        logger.info(f"Dry run: would be saved to {out_file}")
    else:
        logger.success(f"File saved to {out_file}")


@cli.command("freeze-features", cls=BaseCommand)
@click.option(
    "-f",
    "--feature",
    "feature_tags",
    required=True,
    multiple=True,
    callback=_tags_callback,
    help="""The tag of the feature to turn on for good. Repeat the option for several features
    (``-f smcp -f c2sc``: small caps from both lowercase and uppercase letters). A font without
    one of them is skipped.""",
)
@click.option(
    "--suffix",
    "family_suffix",
    required=True,
    help="""The suffix of the new family, also in the names of the files: with ``SC``, ``Haultin``
    becomes ``Haultin SC`` and ``Haultin-Black.otf`` gives ``HaultinSC-Black.otf``.""",
)
@make_options(_VARIANT_OPTIONS)
def freeze_features(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Makes a new family where some GSUB features are always on.

    For the applications that do not support a feature: ``-f smcp --suffix SC`` makes a family
    whose small letters are the small caps of the font. Each character gets the glyph that the
    features give it; the kerning and the other features work as with the features turned on. The
    glyphs left over, such as the small letters, are removed.

    Only the substitutions of a glyph with another one can be always on: not the ligatures, nor
    the fractions.

    The fonts are always new files: the original ones are never changed.
    """

    def task(
        font: Font,
        feature_tags: tuple[str, ...],
        family_suffix: str,
        keep_glyphs: bool,
        output_dir: Path | None,
        overwrite: bool,
        reorder_tables: bool,
        dry_run: bool,
    ) -> None:
        found = font.t_gsub.get_feature_tags() if "GSUB" in font.ttfont else set()
        missing = [tag for tag in feature_tags if tag not in found]
        if missing:
            logger.skip(f"Feature not found: {', '.join(missing)}. No font was made")  # type: ignore
            return
        others = unfreezable_lookups(font.ttfont, feature_tags)
        reserved = has_reserved_font_name(font.ttfont)
        count = freeze(font, feature_tags, keep_glyphs=keep_glyphs)
        if not count:
            logger.skip("These features change no character alone. No font was made")  # type: ignore
            return
        if others:
            logger.warning(
                f"{others} lookups of these features are left out, as they do more than put a "
                "glyph in the place of another one: some characters can look as without the features"
            )
        append_family_suffix(font, family_suffix)
        _warn_reserved(reserved)
        logger.info(f"{count} characters changed")
        save = SaveOptions(
            output_dir=output_dir,
            overwrite=overwrite,
            reorder_tables=reorder_tables,
            dry_run=dry_run,
        )
        _save_variant(font, save, family_suffix)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.save_if_modified = False
    runner.run()


def _warn_reserved(reserved: bool) -> None:
    if reserved:
        logger.warning(
            "The license reserves the name of the font (Reserved Font Name): a changed font can't "
            "be distributed with it, also with a suffix"
        )


@cli.command("remove-features", cls=BaseCommand)
@click.option(
    "-f",
    "--feature",
    "feature_tags",
    required=True,
    multiple=True,
    callback=_tags_callback,
    help="The tag of the feature to remove. Repeat the option for several features.",
)
@click.option(
    "--suffix",
    "family_suffix",
    help="""A suffix for the family and for the names of the files. Without it the fonts keep the
    names of the original ones, and ``-out`` is required: the two can't be installed together.""",
)
@make_options(_VARIANT_OPTIONS)
def remove_features_command(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Makes smaller copies of the fonts, without some features and the glyphs that only they use.

    For the fonts whose features are in a family of their own, made with ``freeze-features``:
    ``-f smcp -f c2sc -out FOLDER`` leaves the small caps out. The features are removed from the
    ``GSUB`` and ``GPOS`` tables. A font that has none of them is copied as it is, so that the
    family stays complete.

    The fonts are always new files: the original ones are never changed.
    """
    options["family_suffix"] = str(options["family_suffix"] or "").strip()  # type: ignore[assignment]
    if not options["family_suffix"] and options["output_dir"] is None:
        raise click.UsageError(
            "The original fonts are never overwritten: choose a folder with -out, or a --suffix."
        )

    def task(
        font: Font,
        feature_tags: tuple[str, ...],
        family_suffix: str,
        keep_glyphs: bool,
        output_dir: Path | None,
        overwrite: bool,
        reorder_tables: bool,
        dry_run: bool,
    ) -> None:
        reserved = has_reserved_font_name(font.ttfont)
        glyphs = len(font.ttfont.getGlyphOrder())
        if remove_features(font, feature_tags, keep_glyphs=keep_glyphs):
            _warn_reserved(reserved)
            logger.info(f"{glyphs - len(font.ttfont.getGlyphOrder())} of {glyphs} glyphs removed")
        else:
            logger.info("The font has none of these features: it is copied as it is")
        if family_suffix:
            append_family_suffix(font, family_suffix)
        save = SaveOptions(
            output_dir=output_dir,
            overwrite=overwrite,
            reorder_tables=reorder_tables,
            dry_run=dry_run,
        )
        _save_variant(font, save, family_suffix)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.save_if_modified = False
    runner.run()
