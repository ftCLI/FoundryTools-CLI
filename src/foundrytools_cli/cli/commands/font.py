from pathlib import Path
from typing import Any, Literal, cast

import click

from foundrytools_cli.cli.utils import BaseCommand, tag_callback, tuple_to_set_callback
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.core.glyphs import has_stored_glyph_names, match_glyph_names

cli = click.Group(help="Font level utilities.")


@cli.command("add-extremes", cls=BaseCommand)
@click.option(
    "--keep-hinting",
    is_flag=True,
    help="Preserve hinting when adding extrema points.",
)
@click.option(
    "--tolerance",
    type=click.FloatRange(min=0),
    default=1.0,
    show_default=True,
    help="Do not add extrema points within this distance (font units) of existing points.",
)
def add_extremes(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Add points at the horizontal and vertical extrema of glyph curves.

    Composite glyphs in TrueType fonts and variable fonts are not modified.
    """

    def task(font: Font, keep_hinting: bool = False, tolerance: float = 1.0) -> bool:
        modified_glyphs = font.add_extremes(
            remove_hinting=not keep_hinting,
            tolerance=tolerance,
        )
        if not modified_glyphs:
            logger.info("No glyphs were modified")
            return False

        logger.opt(colors=True).info(
            f"{len(modified_glyphs)} glyphs were modified: "
            f"<lc>{', '.join(sorted(modified_glyphs))}</lc>"
        )
        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("correct-contours", cls=BaseCommand)
@click.option(
    "-ma",
    "--min-area",
    type=click.IntRange(min=0),
    default=25,
    show_default=True,
    help="""
        All subpaths with a bounding box less than this value, in square units, will be removed
        (the default is the same as afdko.checkoutlinesufo). Set to 0 to disable this feature.
        """,
)
@click.option(
    "--keep-hinting",
    "remove_hinting",
    is_flag=True,
    flag_value=False,
    default=True,
    help="Keep hinting for unmodified glyphs, default is to drop hinting",
)
@click.option(
    "--ignore-errors",
    is_flag=True,
    help="""
        Ignore errors while correcting contours, thus keeping the tricky glyphs unchanged.
        """,
)
@click.option(
    "--keep-unused-subroutines",
    "remove_unused_subroutines",
    is_flag=True,
    flag_value=False,
    default=True,
    help="""
        Keep unused subroutines in CFF table after removing overlaps, default is to remove them
        if any glyphs are modified.
        """,
)
def correct_contours(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Correct contours of the given fonts by removing overlaps, correcting the direction of the
    contours, and removing tiny paths.

    Fixing procedure:

    * Remove overlaps in the contours of the glyphs.
    * Correct the direction of the contours.
    * Remove tiny paths.
    """

    def task(
        font: Font,
        min_area: int = 25,
        remove_hinting: bool = True,
        ignore_errors: bool = False,
        remove_unused_subroutines: bool = True,
    ) -> bool:
        logger.info("Correcting contours...")
        modified_glyphs = font.correct_contours(
            min_area=min_area,
            remove_hinting=remove_hinting,
            ignore_errors=ignore_errors,
            remove_unused_subroutines=remove_unused_subroutines,
        )

        if not modified_glyphs:
            logger.info("No glyphs were modified")
            return False

        logger.opt(colors=True).info(
            f"{len(modified_glyphs)} glyphs were modified: <lc>{', '.join(modified_glyphs)}</lc>"
        )
        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("del-table", cls=BaseCommand)
@click.option(
    "-t",
    "--table-tag",
    required=True,
    callback=tag_callback,
    help="The table tag to delete. Tags shorter than 4 characters are padded with spaces.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Also delete a table that the font needs (head, maxp, cmap, glyf, CFF...).",
)
def del_table(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Delete a table from the font file.

    The tables that a font cannot work without (``head``, ``hhea``, ``maxp``, ``OS/2``, ``name``,
    ``cmap``, ``post``, ``hmtx``, ``glyf``, ``loca``, ``CFF ``, ``CFF2``) are deleted only with
    ``--force``.
    """
    required_tables = {"head", "hhea", "maxp", "OS/2", "name", "cmap", "post", "hmtx"}
    required_tables |= {"glyf", "loca", "CFF ", "CFF2"}
    table_tag = str(options["table_tag"])
    if table_tag in required_tables and not options.get("force"):
        raise click.UsageError(
            f"'{table_tag.strip()}' is a required table: use --force to delete it."
        )

    def task(font: Font, table_tag: str) -> bool:
        if table_tag not in font.ttfont:
            logger.warning(f"Table '{table_tag}' not found in the font.")
            return False
        return font.del_table(table_tag=table_tag)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("rebuild", cls=BaseCommand)
def rebuild(input_path: Path, **options: dict[str, Any]) -> None:
    """Rebuild the font by saving it as XML to a temporary stream and then loading it back."""

    def task(font: Font) -> bool:
        logger.info("Rebuilding font...")
        font.rebuild()
        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


def _select_glyphs(
    font: Font, patterns: tuple[str, ...], glyph_ids: set[int], unreachable_only: bool
) -> set[str]:
    """The glyphs that remove-glyphs selects, with warnings for what matches nothing."""
    glyph_order = font.ttfont.getGlyphOrder()
    selected, unmatched = match_glyph_names(glyph_order, patterns)
    bad_ids = sorted(i for i in glyph_ids if not 0 <= i < len(glyph_order))
    selected.update(glyph_order[i] for i in glyph_ids if i not in bad_ids)
    if unmatched:
        logger.opt(colors=True).warning(
            "Glyphs not found in the font: <lc>{}</lc>", ", ".join(sorted(unmatched))
        )
    if bad_ids:
        logger.opt(colors=True).warning(
            "Glyph IDs out of range: <lc>{}</lc>", ", ".join(map(str, bad_ids))
        )
    if not unreachable_only:
        return selected
    unreachable = font.find_unreachable_glyphs()
    if not patterns and not glyph_ids:
        return unreachable
    reachable = sorted(selected.difference(unreachable))
    if reachable:
        logger.opt(colors=True).info(
            "Glyphs kept because they are reachable: <lc>{}</lc>", ", ".join(reachable)
        )
    return selected & unreachable


@cli.command("remove-glyphs", cls=BaseCommand)
@click.option(
    "-gn",
    "--glyph-name",
    "glyph_names_to_remove",
    type=str,
    multiple=True,
    help="""
    The names of the glyphs to remove, or glob patterns: ``*`` matches any characters, ``?`` one
    character, ``[...]`` one of the characters. For example, ``-gn "*.varAlt*"`` removes every
    glyph with a ``.varAlt`` suffix. Quote the patterns, so that the shell does not expand them.
    """,
)
@click.option(
    "-gid",
    "--glyph-id",
    "glyph_ids_to_remove",
    type=int,
    multiple=True,
    help="The glyph IDs to remove.",
    callback=tuple_to_set_callback,
)
@click.option(
    "-u",
    "--unreachable",
    "unreachable_only",
    is_flag=True,
    help="""
    Remove only the glyphs that are not reachable from the cmap or from the OpenType features.
    With ``-gn``/``-gid``, the selected glyphs that are reachable are kept; alone, every unreachable
    glyph is removed.
    """,
)
def remove_glyphs(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Remove glyphs from a font file.

    Glyphs used as components of the remaining glyphs are kept, and the OpenType features that use
    the removed glyphs are updated.
    """
    if (
        not options.get("glyph_names_to_remove")
        and not options.get("glyph_ids_to_remove")
        and not options.get("unreachable_only")
    ):
        raise click.UsageError(
            "You must provide at least one glyph name, pattern or ID to remove, or --unreachable."
        )

    def task(
        font: Font,
        glyph_names_to_remove: tuple[str, ...] = (),
        glyph_ids_to_remove: set[int] | None = None,
        unreachable_only: bool = False,
    ) -> bool:
        requested = _select_glyphs(
            font, glyph_names_to_remove, glyph_ids_to_remove or set(), unreachable_only
        )
        requested.discard(".notdef")
        if not requested:
            return False
        removed_glyphs = font.remove_glyphs(glyph_names_to_remove=set(requested))
        kept = sorted(requested.difference(removed_glyphs))
        if kept:
            logger.opt(colors=True).warning(
                "Glyphs kept because other glyphs use them as components: <lc>{}</lc>",
                ", ".join(kept),
            )
        if removed_glyphs:
            logger.opt(colors=True).info(
                "Removed {} glyphs: <lc>{}</lc>",
                len(removed_glyphs),
                ", ".join(sorted(removed_glyphs)),
            )
            return True

        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("rename-glyph", cls=BaseCommand)
@click.option("-old", "--old-name", required=True, help="The old name of the glyph.")
@click.option("-new", "--new-name", required=True, help="The new name of the glyph.")
def rename_glyph(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Rename a glyph in a font file.
    """

    def task(font: Font, old_name: str, new_name: str) -> bool:
        try:
            result = font.rename_glyph(old_name=old_name, new_name=new_name)
        except ValueError as e:
            logger.error(str(e))
            return False
        if result:
            logger.opt(colors=True).info(
                f"Renamed glyph: <lc>{old_name}</lc> to <lc>{new_name}</lc>"
            )
            return True

        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("rename-glyphs", cls=BaseCommand)
@click.option(
    "-s",
    "--source-file",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    required=True,
    help="The source font file to get the glyph order from.",
)
def rename_glyphs(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Rename glyphs in a font file based on the glyph order of another font file.
    """

    source_file = cast(Path, options.pop("source_file"))
    try:
        with Font(source_file) as source_font:
            new_glyph_order = source_font.ttfont.getGlyphOrder()
    except Exception as e:
        raise click.BadParameter(
            f"cannot read {source_file}: {e}", param_hint="--source-file"
        ) from e

    def task(font: Font) -> bool:
        old_glyph_order = font.ttfont.getGlyphOrder()
        if len(old_glyph_order) != len(new_glyph_order):
            logger.error(
                f"The font has {len(old_glyph_order)} glyphs, the source font "
                f"{len(new_glyph_order)}: the glyph orders must have the same length"
            )
            return False

        if old_glyph_order == new_glyph_order:
            logger.warning("The glyph order of the source font is the same as the current font.")
            return False

        return font.rename_glyphs(new_glyph_order=new_glyph_order)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("set-production-names", cls=BaseCommand)
@click.option(
    "--store-names",
    is_flag=True,
    help="""
    Set the post table of TrueType fonts that do not store glyph names (format 3) to format 2, so
    that the production names are saved. Without it, those fonts are skipped.
    """,
)
def set_production_names(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Set the production names of glyphs in a font file.

    Names come from the cmap first (the lowest codepoint of each glyph), then from the base glyph
    of suffixed names (``uni00E9.sc`` becomes ``eacute.sc``), from the glyph name itself and from
    the components of ligatures. A glyph whose production name is already used keeps its name.
    """

    def task(font: Font, store_names: bool = False) -> bool:
        if not store_names and not has_stored_glyph_names(font):
            logger.warning(
                "The font does not store glyph names (TrueType font with a format 3 post table): "
                "use --store-names to set the post table to format 2"
            )
            return False

        renamed_glyphs = font.set_production_names(store_names=store_names)

        if renamed_glyphs:
            logger.info("Renamed glyphs:")
            for old_name, new_name in renamed_glyphs:
                logger.opt(colors=True).info(f"  {old_name} -> <lc>{new_name}</lc>")

        return font.is_modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("sort-glyphs", cls=BaseCommand)
@click.option(
    "-by",
    "--sort-by",
    type=click.Choice(["unicode", "alphabetical", "cannedDesign"]),
    default="unicode",
    show_default=True,
    help="""
    The method to sort the glyphs.

    \b
    * unicode: Sort the glyphs based on their Unicode values.
    * alphabetical: Sort the glyphs alphabetically.
    * cannedDesign: Sort glyphs into a design process friendly order.
    """,
)
def sort_glyphs(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Sort the glyphs in a font file.
    """

    def task(
        font: Font,
        sort_by: Literal["unicode", "alphabetical", "cannedDesign"] = "unicode",
    ) -> bool:
        return font.sort_glyphs(sort_by=sort_by)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()
