from fractions import Fraction
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.operations import command_from
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app.fix_vertical_metrics import Method as VerticalMetricsMethod
from foundrytools_cli.lib.operations import all_operations

cli = click.Group(help="Fix font errors.")

# Commands built from the operations catalog.
for _operation in all_operations("fix"):
    cli.add_command(command_from(_operation))


@cli.command("vertical-metrics", cls=BaseCommand)
@click.option(
    "-m",
    "--method",
    type=click.Choice([m.value for m in VerticalMetricsMethod]),
    default=VerticalMetricsMethod.GF.value,
    show_default=True,
    help="""
    How the typo and hhea values are computed.

    ``gf``: the Google Fonts scheme. The ascender is the top of Abreveacute (U+1EAE), or Agrave
    (U+00C0), in the tallest font or instance of the family; the descender is the deepest descender
    of the lowercase a-z.

    ``bbox``: the family bounding box, the same as the win values.

    ``keep-line-height``: keep each font's current line height, for families already in use. If
    USE_TYPO_METRICS is on, the typo line gap is split between ascender and descender; otherwise
    the typo values take the old win values.

    With every method, the win values are set to the family bounding box, the line gaps to 0 and
    USE_TYPO_METRICS is turned on.
    """,
)
@click.option(
    "--ascender",
    type=int,
    help="Set the typo and hhea ascender to this value, in font units.",
)
@click.option(
    "--descender",
    type=int,
    help="Set the typo and hhea descender to this value, in font units (negative).",
)
@click.option(
    "--line-gap",
    type=click.IntRange(min=0),
    help="Set the typo and hhea line gap to this value, in font units. Defaults to 0.",
)
@click.option(
    "--min-line-height",
    type=click.FloatRange(min=0),
    default=1.2,
    show_default=True,
    help="""
    With the gf method, the minimum line height as a multiple of the em. If the reference glyphs
    give a shorter line, the missing space is added half to the ascender and half to the
    descender (the line gap stays 0). Use 0 to keep the measured values.
    """,
)
@click.option(
    "--single-family",
    is_flag=True,
    default=False,
    help="""
    Treat all the fonts found as one family. By default, fonts are grouped by their typographic
    family name (name ID 16, or name ID 1).
    """,
)
def fix_vertical_metrics(  # noqa: C901
    input_path: Path,
    method: str,
    ascender: int | None,
    descender: int | None,
    line_gap: int | None,
    min_line_height: float,
    single_family: bool,
    **options: dict[str, Any],
) -> None:
    """
    Make the vertical metrics consistent across each font family.

    All the fonts of a family get the same values. The glyphs are measured directly, at every
    named instance and at the corners of the design space for variable fonts, so that the win
    values cover every glyph of the family. Fonts with different unitsPerEm are supported.

    An OS/2 table older than version 4 is upgraded to version 4, because USE_TYPO_METRICS is not
    defined before it.

    More info: https://googlefonts.github.io/gf-guide/metrics.html
    """
    from foundrytools_cli.lib.app import fix_vertical_metrics as vm

    vm_method = VerticalMetricsMethod(method)

    def key(font: Font) -> str:
        return "" if single_family else vm.family_key(font)

    families: dict[str, vm.FamilyMeasure] = {}
    warned: set[tuple[str, str]] = set()

    def warn_once(family: str, message: str) -> None:
        # Family-wide warnings are shown for the first font of the family only.
        if (family, message) not in warned:
            warned.add((family, message))
            logger.warning(f"{family}: {message}" if family else message)

    def task(font: Font) -> bool:
        family = key(font)
        if family not in families:
            logger.error("The family of this font could not be measured")
            return False
        result = vm.run(
            font,
            families[family],
            method=vm_method,
            ascender=ascender,
            descender=descender,
            line_gap=line_gap,
            min_line_height=Fraction(min_line_height).limit_denominator(1000),
        )
        m = result.metrics
        logger.info(
            f"typo {m.typo_ascender}/{m.typo_descender}/{m.typo_line_gap}, "
            f"hhea {m.hhea_ascender}/{m.hhea_descender}/{m.hhea_line_gap}, "
            f"win {m.win_ascent}/{m.win_descent}"
        )
        if result.os2_upgraded_from is not None:
            logger.info(f"OS/2 table upgraded from version {result.os2_upgraded_from} to 4")
        for name in result.fallbacks:
            warn_once(family, f"no reference glyph for the {name}, the bounding box is used")
        if result.mvar_tags:
            logger.warning(
                f"MVAR varies {', '.join(result.mvar_tags)}: these values may differ in instances"
            )
        low, high = vm.RECOMMENDED_LINE_HEIGHT
        if result.line_height is not None and not low <= result.line_height <= high:
            warn_once(
                family,
                f"line height is {float(result.line_height):.0%} of the em, "
                f"{float(low):.0%}-{float(high):.0%} is recommended",
            )
        return result.modified

    runner = TaskRunner(input_path=input_path, task=task, **options)

    # First pass: measure every family, with the same finder options and filter used to save.
    for font in runner.generate_fonts():
        with font:
            try:
                measure = vm.measure(font)
                family = key(font)
            except Exception as e:
                # The font fails again, and is reported, when the fonts are fixed.
                logger.warning(f"{font.file}: not measured ({type(e).__name__}: {e})")
                continue
            families[family] = families[family].merge(measure) if family in families else measure

    runner.run()
