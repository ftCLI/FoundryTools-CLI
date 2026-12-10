from pathlib import Path
from typing import Any, Literal

import click
from fontTools.misc.cliTools import makeOutputFileName
from fontTools.ttLib.tables._f_v_a_r import Axis, NamedInstance
from pathvalidate import sanitize_filename

from foundrytools_cli.cli.commands.converter.ttf_to_otf import ttf2otf, ttf2otf_with_tx
from foundrytools_cli.cli.utils import BaseCommand, choice_to_int_callback
from foundrytools_cli.cli.utils.logger import log_exception, logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.cli.utils.timer import Timer
from foundrytools_cli.lib import Font, FontFinder
from foundrytools_cli.lib.app.var2static import (
    BadInstanceError,
    UpdateNameTableError,
    Var2StaticError,
    check_update_name_table,
)
from foundrytools_cli.lib.app.var2static import run as var2static
from foundrytools_cli.lib.constants import T_DSIG, WOFF2_FLAVOR, WOFF_FLAVOR
from foundrytools_cli.lib.utils.css_builder import WebFontEntry, write_css_kits


def _select_instance_coordinates(axes: list[Axis]) -> NamedInstance:
    click.secho("\nSelect coordinates:")
    selected_coordinates = {}
    selected_instance = NamedInstance()
    for a in axes:
        axis_tag = a.axisTag
        min_value = a.minValue
        max_value = a.maxValue
        coordinates = click.prompt(
            f"{axis_tag} ({min_value} - {max_value})",
            type=click.FloatRange(min_value, max_value),
        )
        selected_coordinates[axis_tag] = coordinates

    selected_instance.coordinates = selected_coordinates

    return selected_instance


cli = click.Group("converter", help="Font conversion utilities.")


@cli.command("otf2ttf", cls=BaseCommand, dry_run=False)
@click.option(
    "-t",
    "--tolerance",
    type=click.FloatRange(min=0.0, max=3.0),
    default=1.0,
    help="""
    Conversion tolerance (0.0-3.0, default 1.0). Low tolerance adds more points but keeps shapes.
    High tolerance adds few points but may change shape.
    """,
)
@click.option(
    "-upm",
    "--target-upm",
    type=click.IntRange(min=16, max=16384),
    help="""
    Set the target UPM value for the converted font.

    Scaling is applied to the font after conversion to TrueType, to avoid scaling a PostScript font
    (which in some cases can lead to corrupted outlines).
    """,
)
def otf_to_ttf(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Convert PostScript flavored fonts to TrueType flavored fonts.
    """

    def task(
        font: Font,
        tolerance: float = 1.0,
        target_upm: int | None = None,
        output_dir: Path | None = None,
        overwrite: bool = True,
        reorder_tables: bool = False,
    ) -> None:
        flavor = font.ttfont.flavor
        suffix = ".ttf" if flavor is not None else ""
        extension = font.get_file_ext() if flavor is not None else ".ttf"
        out_file = font.get_file_path(
            output_dir=output_dir, overwrite=overwrite, extension=extension, suffix=suffix
        )

        tolerance = tolerance / 1000 * font.t_head.units_per_em

        logger.info("Converting to TTF...")
        font.to_ttf(max_err=tolerance, reverse_direction=True)

        if target_upm:
            logger.info(f"Scaling UPM to {target_upm}...")
            font.scale_upm(target_upm=target_upm)

        font.save(out_file, reorder_tables=reorder_tables)
        logger.success(f"File saved to {out_file}")

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.save_if_modified = False
    runner.filter.filter_out_tt = True
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("ttf2otf", cls=BaseCommand, dry_run=False)
@click.option(
    "-m",
    "--mode",
    type=click.Choice(["qu2cu", "tx"]),
    default="qu2cu",
    show_default=True,
    help="""
    Conversion mode. By default, the script uses the ``qu2cu`` mode. Quadratic curves are
    converted to cubic curves using the Qu2CuPen. Use the ``tx`` mode to use the tx tool
    from AFDKO to generate the CFF table instead of the Qu2CuPen.
    """,
)
@click.option(
    "-t",
    "--tolerance",
    type=click.FloatRange(min=0.0, max=3.0),
    default=1.0,
    help="""
    Conversion tolerance (0.0-3.0, default 1.0). Low tolerance adds more points but keeps shapes.
    High tolerance adds few points but may change shape.

    This option is only used in the ``qu2cu`` mode.
    """,
)
@click.option(
    "--simplify",
    type=click.IntRange(min=0, max=3),
    default=0,
    show_default=True,
    help="""
    Merge adjacent smooth cubic segments after conversion to reduce the number of nodes
    (experimental, 0-3). The value is the maximum deviation of a merge, as a multiple of the
    tolerance; 0 disables it. Extrema and corners are always kept. Requires --correct-contours.
    This option is only used in the ``qu2cu`` mode.
    """,
)
@click.option(
    "-upm",
    "--target-upm",
    type=click.IntRange(min=16, max=16384),
    default=None,
    help="""
    Set the target UPM value for the converted font.

    Scaling is applied to the TrueType font before conversion, to avoid scaling a PostScript font
    (which in some cases can lead to corrupted outlines).
    """,
)
@click.option(
    "-cc/-no-cc",
    "--correct-contours/--no-correct-contours",
    is_flag=True,
    default=True,
    show_default=True,
    help="""
    Correct contours with pathops during conversion (removes overlaps and tiny contours, corrects
    direction).
    """,
)
@click.option(
    "-co/-no-co",
    "--check-outlines/--no-check-outlines",
    is_flag=True,
    default=False,
    show_default=True,
    help="Perform a further check with ``afdko.checkoutlinesufo`` after conversion.",
)
@click.option(
    "-subr/-no-subr",
    "--subroutinize/--no-subroutinize",
    is_flag=True,
    default=True,
    show_default=True,
    help="Subroutinize the font with ``cffsubr`` after conversion.",
)
@click.option(
    "--recalc-hinting-data",
    is_flag=True,
    default=False,
    help="""
    Recalculate the hinting zones (BlueValues, OtherBlues, BlueScale, BlueShift) and stems (StdHW,
    StdVW, StemSnapH, StemSnapV) after conversion, as ``otf recalc-zones --replace`` and ``otf
    recalc-stems`` do. Without them, ``otf autohint`` cannot hint the converted font.
    """,
)
def ttf_to_otf(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Convert TrueType flavored fonts to PostScript flavored fonts.
    """

    if options["mode"] == "tx":
        options.pop("tolerance")
        options.pop("simplify")
        task = ttf2otf_with_tx
    else:
        task = ttf2otf  # type: ignore

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.save_if_modified = False
    runner.filter.filter_out_ps = True
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("wf2ft", cls=BaseCommand)
@click.option(
    "-f",
    "--format",
    "in_format",
    type=click.Choice(["woff", "woff2"]),
    default=None,
    help="""
    By default, the script converts both woff and woff2 flavored web fonts to SFNT fonts
    (TrueType or OpenType). Use this option to convert only woff or woff2 flavored web
    fonts.
    """,
)
def web_to_sfnt(
    input_path: Path,
    in_format: Literal["woff", "woff2"] | None,
    **options: dict[str, Any],
) -> None:
    """
    Convert WOFF and WOFF2 fonts to SFNT fonts.
    """
    runner = TaskRunner(input_path=input_path, task=Font.to_sfnt, **options)
    runner.filter.filter_out_sfnt = True
    runner.force_modified = True
    if in_format == "woff":
        runner.filter.filter_out_woff2 = True
    elif in_format == "woff2":
        runner.filter.filter_out_woff = True
    runner.run()


@cli.command("ft2wf", cls=BaseCommand, dry_run=False)
@click.option(
    "-f",
    "--format",
    "out_format",
    type=click.Choice(["woff", "woff2"]),
    default=None,
    help="""
    By default, the script converts SFNT fonts to both woff and woff2 flavored web fonts.
    Use this option to convert only to woff or woff2 flavored web fonts.
    """,
)
@click.option(
    "--remove-unused-glyphs",
    is_flag=True,
    default=False,
    help="Remove the glyphs that are not reachable from the cmap or from OpenType features.",
)
@click.option(
    "--obfuscate-names",
    is_flag=True,
    default=False,
    help="""
    Replace the family, full, unique and PostScript names with hashes, so that the web font does
    not expose the original names. The style name and the other records are kept. Output files are
    named after the obfuscated PostScript name.
    """,
)
@click.option(
    "--remove-non-windows-names",
    is_flag=True,
    default=False,
    help="Remove the name records whose platform is not Windows (platform ID 3).",
)
@click.option(
    "--remove-dsig",
    is_flag=True,
    default=False,
    help="Remove the DSIG table, which is not needed in web fonts.",
)
@click.option(
    "--css-kit",
    is_flag=True,
    default=False,
    help="""
    Write a fonts.css file in each output folder, with one @font-face rule per font and one class
    per family and OpenType feature.
    """,
)
def sfnt_to_web(input_path: Path, **options: dict[str, Any]) -> None:  # noqa: C901
    """
    Convert SFNT fonts to WOFF and/or WOFF2 fonts.
    """
    css_entries: list[WebFontEntry] = []
    css_kit = bool(options.pop("css_kit", False))

    def task(  # noqa: C901
        font: Font,
        output_dir: Path | None = None,
        out_format: Literal["woff", "woff2"] | None = None,
        overwrite: bool = True,
        reorder_tables: bool = False,
        remove_unused_glyphs: bool = False,
        obfuscate_names: bool = False,
        remove_non_windows_names: bool = False,
        remove_dsig: bool = False,
    ) -> None:
        suffix = font.get_file_ext()
        source_file = font.file

        out_formats = [WOFF_FLAVOR, WOFF2_FLAVOR] if out_format is None else [out_format]

        if remove_unused_glyphs:
            logger.info("Removing unused glyphs...")
            removed = font.remove_unused_glyphs()
            logger.info(f"Removed {len(removed)} unused glyphs")

        family = ""
        if obfuscate_names:
            logger.info("Obfuscating names...")
            family, ps_name = font.obfuscate_names()
            if source_file is not None:
                source_file = source_file.with_name(ps_name + source_file.suffix)

        if css_kit:
            family = family or font.t_name.get_best_family_name()
            weight = int(font.t_os_2.table.usWeightClass) if "OS/2" in font.ttfont else 400
            italic = font.flags.is_italic
            features = font.get_features()

        if remove_non_windows_names:
            removed_names = font.remove_non_windows_names()
            logger.info(f"Removed {removed_names} non-Windows name records")

        if remove_dsig and T_DSIG in font.ttfont:
            del font.ttfont[T_DSIG]
            logger.info("Removed the DSIG table")

        for flavor in out_formats:
            logger.info(f"Converting to {flavor.upper()}")
            if flavor == WOFF_FLAVOR:
                font.to_woff()
            else:
                font.to_woff2()
            out_file = font.get_file_path(
                file=source_file, output_dir=output_dir, overwrite=overwrite, suffix=suffix
            )
            font.save(out_file, reorder_tables=reorder_tables)
            logger.success(f"File saved to {out_file}")
            if css_kit:
                css_entries.append(
                    WebFontEntry(
                        file=out_file,
                        format=flavor,
                        family=family,
                        weight=weight,
                        italic=italic,
                        features=features,
                    )
                )

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_woff = True
    runner.filter.filter_out_woff2 = True
    runner.save_if_modified = False
    runner.run()

    if css_kit and css_entries:
        for css_file in write_css_kits(css_entries, overwrite=bool(options.get("overwrite", True))):
            logger.success(f"CSS saved to {css_file}")


@cli.command("var2static", cls=BaseCommand, dry_run=False)
@click.option(
    "-ol",
    "--overlap-mode",
    "overlap",
    type=click.Choice(["0", "1", "2", "3"]),
    default="1",
    show_default=True,
    callback=choice_to_int_callback,
    help="""
    The overlap mode to use when converting variable fonts to static fonts.

    See https://fonttools.readthedocs.io/en/latest/varLib/instancer.html#fontTools.varLib.instancer.instantiateVariableFont

    \b
    0: KEEP_AND_DONT_SET_FLAGS
    1: KEEP_AND_SET_FLAGS
    2: REMOVE
    3: REMOVE_AND_IGNORE_ERRORS
    """,
)
@click.option(
    "-s",
    "--select-instance",
    is_flag=True,
    help="Select a single instance with custom axis values.",
)
def variable_to_static(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Convert variable fonts to static fonts.
    """

    def task(
        var_font: Font,
        select_instance: bool = False,
        overlap: int = 1,
        output_dir: Path | None = None,
        overwrite: bool = True,
        reorder_tables: bool = False,
        recalc_bboxes: bool = True,
        recalc_timestamp: bool = False,
    ) -> None:
        if select_instance:
            axes = var_font.t_fvar.table.axes
            selected_instance = _select_instance_coordinates(axes)
            requested_instances = [selected_instance]
        else:
            requested_instances = var_font.t_fvar.table.instances

        if not requested_instances:
            raise ValueError("No instances found in the variable font.")

        if output_dir is None:
            if var_font.file is None:
                raise ValueError("Cannot determine the output directory.")
            output_dir = var_font.file.parent

        try:
            check_update_name_table(var_font)
            update_font_names = True
        except UpdateNameTableError as e:
            logger.warning(f"The name table cannot be updated: {e}")
            update_font_names = False

        for i, instance in enumerate(requested_instances, start=1):
            logger.info(f"Exporting instance {i} of {len(requested_instances)}")
            try:
                static_font, file_name = var2static(var_font, instance, update_font_names, overlap)
            except (BadInstanceError, Var2StaticError) as e:
                log_exception(e)
                continue

            out_file = makeOutputFileName(
                sanitize_filename(file_name), output_dir, overWrite=overwrite
            )
            static_font.ttfont.recalcBBoxes = recalc_bboxes
            static_font.ttfont.recalcTimestamp = recalc_timestamp
            static_font.save(out_file, reorder_tables=reorder_tables)
            static_font.close()
            logger.success(f"Static instance saved to {out_file}\n")

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_static = True
    runner.save_if_modified = False
    runner.run()


@cli.command("ttc2sfnt", cls=BaseCommand, dry_run=False)
def ttc_to_sfnt(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Extract fonts from a TTCollection file.

    Each font is named after its PostScript name. When two fonts of a collection have the same
    PostScript name, the second one gets a ``#1`` suffix.
    """
    recursive = bool(options.get("recursive", False))
    overwrite = bool(options.get("overwrite", True))
    recalc_bboxes = bool(options.get("recalc_bboxes", True))
    recalc_timestamp = bool(options.get("recalc_timestamp", False))
    reorder_tables = bool(options.get("reorder_tables", False))

    finder = FontFinder(input_path)
    finder.options.recursive = recursive
    timer_1 = Timer(
        logger=logger.opt(colors=True).info, text="Elapsed time <cyan>{:0.4f} seconds</>"
    )
    timer_2 = Timer(
        logger=logger.opt(colors=True).info,
        text="Processing time: <cyan>{:0.4f} seconds</>",
    )
    timer_1.start()
    found = failed = 0
    for collection in finder.generate_collections():
        found += 1
        timer_2.start()
        collection_file = Path(collection.fonts[0].reader.file.name)
        output_dir = options.get("output_dir") or collection_file.parent
        logger.info(f"Converting {collection_file} ({len(collection.fonts)} fonts in collection)")
        written: set[Path] = set()
        for font in collection.fonts:
            try:
                font.recalcBBoxes = recalc_bboxes
                font.recalcTimestamp = recalc_timestamp
                font_wrapper = Font(font)
                font_wrapper.ensure_postscript_name()
                file_stem = sanitize_filename(font_wrapper.t_name.get_debug_name(6))
                file_ext = font_wrapper.get_file_ext()
                out_file = Path(
                    makeOutputFileName(
                        file_stem, outputDir=output_dir, overWrite=overwrite, extension=file_ext
                    )
                )
                if out_file in written:
                    # Another font of this collection has the same name: do not overwrite it.
                    out_file = Path(
                        makeOutputFileName(
                            file_stem, outputDir=output_dir, overWrite=False, extension=file_ext
                        )
                    )
                font_wrapper.save(out_file, reorder_tables=reorder_tables)
                written.add(out_file)
                logger.success(f"File saved to {out_file}")
            except Exception as e:
                log_exception(e)
                failed += 1
        collection.close()
        timer_2.stop()
        print()
    if not found:
        logger.error(f"No font collections found in {input_path}")
        failed += 1
    timer_1.stop()
    if failed:
        click.get_current_context().exit(1)
