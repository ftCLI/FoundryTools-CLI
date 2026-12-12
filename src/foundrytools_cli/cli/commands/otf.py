from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import click

from foundrytools_cli.cli.utils import BaseCommand, make_options
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import otf_recalc_stems, otf_recalc_zones
from foundrytools_cli.lib.app.otf_autohint import OTFAutohintError
from foundrytools_cli.lib.app.otf_autohint import run as otf_autohint
from foundrytools_cli.lib.app.otf_check_outlines import run as otf_check_outlines
from foundrytools_cli.lib.app.otf_dehint import run as otf_dehint
from foundrytools_cli.lib.app.otf_recalc_stems import run as get_stems
from foundrytools_cli.lib.app.otf_recalc_zones import run as get_zones
from foundrytools_cli.lib.utils.path_tools import get_temp_file_path

cli = click.Group(help="Utilities for editing OpenType-PS fonts.")

# Number of stem groups logged by ``recalc-stems --report`` for each direction.
REPORT_MAX_GROUPS = 15


def subroutinize_flag() -> Callable:
    """
    Add the ``subroutinize`` option to a click command.

    Returns:
        t.Callable: A decorator that adds the ``subroutinize`` option to a click command
    """
    _subroutinize_flag = [
        click.option(
            "-subr/-no-subr",
            "--subroutinize/--no-subroutinize",
            "subroutinize",
            default=True,
            show_default=True,
            help="Subroutinize the font with ``cffsubr`` after processing.",
        )
    ]
    return make_options(_subroutinize_flag)


@cli.command("autohint", cls=BaseCommand, dry_run=False)
@click.option(
    "-ac",
    "--allow-changes",
    "allowChanges",
    is_flag=True,
    default=False,
    help="""
    Allow changes to the glyphs outlines.
    """,
)
@click.option(
    "-nzs",
    "--no-zones-stems",
    "allowNoBlues",
    is_flag=True,
    default=False,
    help="""
    Allow the font to have no alignment zones nor stem widths.
    """,
)
@click.option(
    "-d",
    "--decimal",
    is_flag=True,
    default=False,
    help="""
    Use decimal coordinates. By default, coordinates are rounded to integers (as in
    ``otfautohint``).
    """,
)
@click.option(
    "-nf",
    "--no-flex",
    "noFlex",
    is_flag=True,
    default=False,
    help="""
    Suppress generation of flex commands.
    """,
)
@click.option(
    "-nh",
    "--no-hint-sub",
    "noHintSub",
    is_flag=True,
    default=False,
    help="""
    Suppress hint substitution.
    """,
)
@subroutinize_flag()
def autohint(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Autohint OpenType-PS fonts with ``afdko.otfautohint``.
    """

    def task(font: Font, subroutinize: bool = True, decimal: bool = False, **kwargs: Any) -> bool:
        logger.info("Autohinting...")

        try:
            # otfautohint rounds the coordinates unless --decimal is passed.
            otf_autohint(font, roundCoords=not decimal, **kwargs)
        except OTFAutohintError as e:
            logger.error(f"Autohinting failed: {e}")
            return False

        if subroutinize:
            font.reload()  # DO NOT REMOVE
            logger.info("Subroutinizing...")
            font.subroutinize()

        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    runner.run()


@cli.command("dehint", cls=BaseCommand, dry_run=False)
@click.option(
    "-dh",
    "--drop-hinting-data",
    is_flag=True,
    help="""
    Drop BlueValues, OtherBlues, FamilyBlues, FamilyOtherBlues, StdHW, StdVW, StemSnapH, and
    StemSnapV from the CFF Private dictionary.
    """,
)
@subroutinize_flag()
def dehint(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Dehint OpenType-PS fonts.
    """

    def task(font: Font, drop_hinting_data: bool = False, subroutinize: bool = True) -> bool:
        logger.info("Dehinting font...")
        if not otf_dehint(font, drop_hinting_data=drop_hinting_data):
            logger.info("The font has no hints")
            return False
        if subroutinize:
            logger.info("Subroutinizing...")
            font.subroutinize()

        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    # CFF2 (variable) fonts are not supported.
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("subr", cls=BaseCommand, dry_run=False)
def subr(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Subroutinize OpenType-PS fonts with ``cffsubr``.
    """

    def task(font: Font) -> bool:
        logger.info("Subroutinizing...")
        return font.subroutinize()

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    runner.run()


@cli.command("desubr", cls=BaseCommand, dry_run=False)
def desubr(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Desubroutinize OpenType-PS fonts with ``cffsubr``.
    """

    def task(font: Font) -> bool:
        logger.info("Desubroutinizing...")
        return font.desubroutinize()

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    runner.run()


@cli.command("check-outlines", cls=BaseCommand, dry_run=False)
@subroutinize_flag()
def check_outlines(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Check the outlines of OpenType-PS fonts with ``afdko.checkoutlinesufo``.
    """

    def task(font: Font, subroutinize: bool = True) -> bool:
        logger.info("Checking outlines")
        if not otf_check_outlines(font):
            logger.info("No outlines were changed")
            return False
        if subroutinize:
            logger.info("Subroutinizing")
            font.subroutinize()

        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("round-coordinates", cls=BaseCommand, dry_run=False)
@click.option(
    "-dh",
    "--drop-hinting-data",
    is_flag=True,
    help="""
    Drop BlueValues, OtherBlues, FamilyBlues, FamilyOtherBlues, StdHW, StdVW, StemSnapH, and
    StemSnapV from the CFF Private dictionary.
    """,
)
@subroutinize_flag()
def round_coordinates(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Round the coordinates of OpenType-PS fonts.
    """

    def task(font: Font, subroutinize: bool = True, drop_hinting_data: bool = False) -> bool:
        logger.info("Rounding coordinates")
        result = font.t_cff_.round_coordinates(drop_hinting_data=drop_hinting_data)
        if not result:
            return False

        logger.info(f"{len(result)} glyphs were modified")

        if subroutinize:
            logger.info("Subroutinizing")
            font.subroutinize()

        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    runner.filter.filter_out_variable = True
    runner.run()


def _log_stems_result(result: otf_recalc_stems.StemsResult, report: bool) -> None:
    # The library logs the deslanting angle of italic fonts.
    if not report:
        return
    for direction, groups in (("Horizontal", result.h_groups), ("Vertical", result.v_groups)):
        logger.info(f"{direction} stems (width: count, glyphs):")
        for group in groups[:REPORT_MAX_GROUPS]:
            logger.info(f"  {group.width}: {group.count}, {' '.join(sorted(group.glyphs))}")


@cli.command("recalc-stems", cls=BaseCommand, dry_run=False)
@click.option(
    "-all",
    "--report-all-stems",
    is_flag=True,
    help="""
    Include stems formed by curved line segments; by default, includes only stems formed by straight
    line segments.
    """,
)
@click.option(
    "--max-distance",
    type=click.IntRange(min=0),
    default=1,
    show_default=True,
    help="""
    The maximum distance between widths to consider as part of the same group.
    """,
)
@click.option(
    "--max-h-stems",
    type=click.IntRange(min=1, max=12),
    default=2,
    show_default=True,
    help="""
    The maximum number of StemSnapH values, StdHW included. Above 2, widths found in a single
    glyph fill the slots that the more frequent widths leave empty.
    """,
)
@click.option(
    "--max-v-stems",
    type=click.IntRange(min=1, max=12),
    default=2,
    show_default=True,
    help="""
    The maximum number of StemSnapV values, StdVW included. Above 2, widths found in a single
    glyph fill the slots that the more frequent widths leave empty. Italic fonts get StdVW only.
    """,
)
@click.option(
    "--use-samples/--all-glyphs",
    default=True,
    show_default=True,
    help="Calculate each value from its default or custom glyph sample, or from the whole font.",
)
@click.option(
    "--std-h-sample",
    multiple=True,
    help="Characters to sample for StdHW; may be repeated. Defaults to the built-in sample.",
)
@click.option(
    "--std-v-sample",
    multiple=True,
    help="Characters to sample for StdVW; may be repeated. Defaults to the built-in sample.",
)
@click.option(
    "--snap-h-sample",
    multiple=True,
    help="Characters to sample for StemSnapH; may be repeated. Defaults to the built-in sample.",
)
@click.option(
    "--snap-v-sample",
    multiple=True,
    help="Characters to sample for StemSnapV; may be repeated. Defaults to the built-in sample.",
)
@click.option(
    "--italic-angle",
    type=click.FloatRange(min=-89, max=89),
    default=None,
    help="""
    Deslant the glyphs by this angle before measuring. Defaults to the italic angle of the post
    table; 0 disables deslanting.
    """,
)
@click.option(
    "--report",
    is_flag=True,
    help="Log the most frequent stem widths and their glyphs, without changing the fonts.",
)
def recalc_stems(input_path: Path, **options: dict[str, Any]) -> None:  # noqa: C901
    """
    Recalculate the hinting stems of OpenType-PS fonts.

    StdHW and StdVW are the most frequent stem widths of their glyph samples. StemSnapH and
    StemSnapV contain them and the next most frequent widths, at least 5 units apart. Italic fonts
    are deslanted before measuring.
    """

    sample_options = ("std_h_sample", "std_v_sample", "snap_h_sample", "snap_v_sample")
    if not options["use_samples"] and any(options[name] for name in sample_options):
        raise click.UsageError("Custom glyph samples cannot be used with --all-glyphs.")

    def task(  # noqa: C901, PLR0913
        font: Font,
        report_all_stems: bool = False,
        max_distance: int = 1,
        max_h_stems: int = 2,
        max_v_stems: int = 2,
        use_samples: bool = True,
        std_h_sample: tuple[str, ...] = (),
        std_v_sample: tuple[str, ...] = (),
        snap_h_sample: tuple[str, ...] = (),
        snap_v_sample: tuple[str, ...] = (),
        italic_angle: float | None = None,
        report: bool = False,
    ) -> bool:
        if not font.is_ps:
            logger.error("Font is not a PostScript font")
            return False

        if font.file is None:
            logger.error("Font has no file path")
            return False

        flavor = font.ttfont.flavor
        temp_file: Path | None = None
        if flavor is not None:
            font.ttfont.flavor = None
            temp_file = get_temp_file_path()
            try:
                font.save(temp_file)
            except Exception:
                temp_file.unlink(missing_ok=True)
                raise
            finally:
                font.ttfont.flavor = flavor
            input_file = temp_file
        else:
            input_file = font.file

        logger.info("Getting stems...")

        def to_codepoints(sample: tuple[str, ...]) -> set[int] | None:
            codepoints = {ord(char) for text in sample for char in text}
            return codepoints or None

        try:
            result = get_stems(
                input_file,
                report_all_stems=report_all_stems,
                max_distance=max_distance,
                max_h_stems=max_h_stems,
                max_v_stems=max_v_stems,
                use_samples=use_samples,
                std_h_codepoints=to_codepoints(std_h_sample),
                std_v_codepoints=to_codepoints(std_v_sample),
                snap_h_codepoints=to_codepoints(snap_h_sample),
                snap_v_codepoints=to_codepoints(snap_v_sample),
                italic_angle=italic_angle,
            )
        finally:
            if temp_file is not None:
                temp_file.unlink(missing_ok=True)

        _log_stems_result(result, report=report)

        # CID-keyed fonts: write to the Private dict of the Font DICT used by the sample glyphs.
        cmap = font.ttfont.getBestCmap() or {}
        sample = otf_recalc_stems.SNAP_H_CHARS + otf_recalc_stems.SNAP_V_CHARS
        fd_index = font.t_cff_.get_fd_index(cmap[ord(c)] for c in sample if ord(c) in cmap)
        current = font.t_cff_.get_hinting_data(fd_index)
        new_values: dict[str, Any] = {
            "StdHW": result.std_hw,
            "StdVW": result.std_vw,
            "StemSnapH": result.stem_snap_h,
            "StemSnapV": result.stem_snap_v,
        }
        for key, value in new_values.items():
            logger.info(f"{key}: {current.get(key)} -> {value}")

        if report:
            return False
        # A StemSnap array with only the Std value is often dropped when the font is saved
        # (otfautohint, cffsubr): it means the same as a missing array.
        current_values = {
            **current,
            "StemSnapH": current.get("StemSnapH") or [current.get("StdHW")],
            "StemSnapV": current.get("StemSnapV") or [current.get("StdVW")],
        }
        if all(current_values.get(key) == value for key, value in new_values.items()):
            return False

        font.t_cff_.set_hinting_data(fd_index=fd_index, **new_values)
        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    runner.filter.filter_out_variable = True
    runner.run()


def _parse_zone(ctx: click.Context, param: click.Parameter, value: tuple[str, ...]) -> dict:
    zones: dict[str, tuple[int, int]] = {}
    for item in value:
        try:
            name, values = item.split("=", 1)
            flat, overshoot = (int(v) for v in values.split(","))
        except ValueError:
            raise click.BadParameter(
                f"'{item}': expected NAME=FLAT,OVERSHOOT, for example x-height=486,498"
            ) from None
        zones[name.strip()] = (flat, overshoot)
    return zones


@cli.command("recalc-zones", cls=BaseCommand, dry_run=False)
@click.option(
    "--replace",
    is_flag=True,
    help="""
    Replace all the zones. By default, the existing zones that are not recalculated (for example
    small caps or superior figures) are kept.
    """,
)
@click.option(
    "-z",
    "--zone",
    "zones",
    multiple=True,
    callback=_parse_zone,
    help=f"""
    Set a zone instead of measuring it, as NAME=FLAT,OVERSHOOT (for example x-height=486,498); may
    be repeated. Known names: {", ".join(otf_recalc_zones.ZONE_NAMES)}. Other names add a zone.
    """,
)
@click.option(
    "--family",
    "family_blues",
    is_flag=True,
    help="""
    Also set FamilyBlues and FamilyOtherBlues: the zones of the standard face of each family (the
    upright font with the weight closest to 400) are written to the other fonts of the family,
    where they differ from their own zones. By default, FamilyBlues and FamilyOtherBlues are left
    unchanged.
    """,
)
@click.option(
    "--single-family",
    is_flag=True,
    help="""
    With --family, treat all the fonts found as one family. By default, fonts are grouped by their
    typographic family name (name ID 16, or name ID 1).
    """,
)
def recalc_zones(  # noqa: C901
    input_path: Path,
    family_blues: bool,
    single_family: bool,
    **options: dict[str, Any],
) -> None:
    """
    Recalculate the hinting zones (BlueValues and OtherBlues) of OpenType-PS fonts.

    Each zone has a flat edge, the most common edge of glyphs such as H, x and n, and an overshoot,
    the median edge of round glyphs such as O and o. Zones are limited to the height allowed by
    BlueScale. Fonts without BlueScale and BlueShift (such as fonts converted from TrueType) get
    the defaults scaled to their units per em.
    """
    from foundrytools_cli.lib.app.fix_vertical_metrics import family_key

    replace = bool(options.get("replace", False))
    zone_overrides = cast(dict, options.get("zones") or {})

    def key(font: Font) -> str:
        return "" if single_family else family_key(font)

    families: dict[str, tuple[tuple[Any, ...], otf_recalc_zones.FamilyZones]] = {}

    def task(font: Font, replace: bool = False, zones: dict | None = None) -> bool:  # noqa: C901
        if not font.is_ps:
            logger.error("Font is not a PostScript font")
            return False

        try:
            result = get_zones(font, keep_existing=not replace, overrides=zones)
        except ValueError as e:
            logger.error(str(e))
            return False

        for zone in result.zones:
            logger.info(f"{zone.name}: {list(zone.bounds)}")
        for kept in result.kept:
            logger.info(f"Kept existing zone {list(kept)}")

        current = font.t_cff_.get_hinting_data(result.fd_index)
        current_blues = current.get("BlueValues")
        current_other_blues = current.get("OtherBlues")
        new_other_blues = result.other_blues or None
        logger.info(f"BlueValues: {current_blues} -> {result.blue_values}")
        logger.info(f"OtherBlues: {current_other_blues} -> {new_other_blues}")
        new_values: dict[str, Any] = {}
        if result.blue_scale is not None:
            logger.info(f"BlueScale: none -> {result.blue_scale}")
            new_values["BlueScale"] = result.blue_scale
        if result.blue_shift is not None:
            logger.info(f"BlueShift: none -> {result.blue_shift}")
            new_values["BlueShift"] = result.blue_shift
        if (current_blues, current_other_blues) != (result.blue_values, new_other_blues):
            new_values["BlueValues"] = result.blue_values
            new_values["OtherBlues"] = new_other_blues

        if family_blues and key(font) in families:
            family = families[key(font)][1]
            new_family_blues, new_family_other_blues = otf_recalc_zones.get_family_blues(
                family, result, font.t_head.units_per_em
            )
            if new_family_blues is None and new_family_other_blues is None:
                logger.info(f"Standard face of the family ({family.name}): no FamilyBlues needed")
            for name, value in (
                ("FamilyBlues", new_family_blues),
                ("FamilyOtherBlues", new_family_other_blues),
            ):
                if current.get(name) != value:
                    logger.info(f"{name}: {current.get(name)} -> {value}")
                    new_values[name] = value

        if not new_values:
            return False

        font.t_cff_.set_hinting_data(fd_index=result.fd_index, **new_values)
        return True

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_tt = True
    runner.filter.filter_out_variable = True

    if family_blues:
        # First pass: find the standard face of each family, with the same finder options and
        # filter used to save, and calculate its zones with the same options.
        for font in runner.generate_fonts():
            with font:
                if not font.is_ps:
                    continue
                try:
                    family = key(font)
                    rank = (*otf_recalc_zones.standard_face_rank(font), str(font.file))
                    if family in families and families[family][0] <= rank:
                        continue
                    result = get_zones(font, keep_existing=not replace, overrides=zone_overrides)
                except Exception as e:
                    # The font fails again, and is reported, when the zones are written.
                    logger.debug(f"{font.file}: not used for FamilyBlues ({e})")
                    continue
                name = font.file.name if font.file else ""
                families[family] = (
                    rank,
                    otf_recalc_zones.FamilyZones(
                        result.blue_values, result.other_blues, font.t_head.units_per_em, name
                    ),
                )
        for family, (_, zones) in families.items():
            label = f"{family}: " if family else ""
            logger.info(f"{label}standard face for FamilyBlues: {zones.name}")

    runner.run()
