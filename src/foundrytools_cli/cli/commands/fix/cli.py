from fractions import Fraction
from pathlib import Path
from typing import Any

import click

from foundrytools_cli.cli.utils import BaseCommand
from foundrytools_cli.cli.utils.logger import logger
from foundrytools_cli.cli.utils.task_runner import TaskRunner
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app.fix_vertical_metrics import Method as VerticalMetricsMethod

cli = click.Group(help="Fix font errors.")


@cli.command("duplicate-components", cls=BaseCommand)
def fix_duplicate_components(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Remove duplicate components.

    fontbakery check id: com.google.fonts/check/glyf_non_transformed_duplicate_components

    Rationale:

    There have been cases in which fonts had faulty double quote marks, with each of them
    containing two single quote marks as components with the same x, y coordinates which makes
    them visually look like single quote marks.

    This check ensures that glyphs do not contain duplicate components which have the same x,
    y coordinates.

    Fixing procedure:

    * Remove duplicate components which have the same x,y coordinates.
    """

    def task(font: Font) -> bool:
        fixed_glyphs = font.t_glyf.remove_duplicate_components()

        if fixed_glyphs:
            logger.opt(colors=True).info(
                f"Removed duplicate components from: <lc>{', '.join(sorted(fixed_glyphs))}</lc>"
            )
            return True

        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_ps = True
    runner.run()


@cli.command("empty-notdef", cls=BaseCommand)
def fix_empty_notdef(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Fixes the empty .notdef glyph by drawing a simple rectangle.

    Glyph 0 must be assigned to a .notdef glyph. The .notdef glyph is very important for providing
    the user feedback that a glyph is not found in the font. This glyph should not be left without
    an outline as the user will only see what looks like a space if a glyph is missing and not be
    aware of the active font’s limitation.
    """
    from foundrytools_cli.lib.app.fix_empty_notdef import run as task

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("fs-selection", cls=BaseCommand)
def fix_fs_selection(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Fixes the style flags (Regular, Italic, Bold) in the ``OS/2.fsSelection`` field and in the
    ``head.macStyle`` field.

    fontbakery check id: com.google.fonts/check/fsselection

    The ``OS/2.fsSelection`` field is a bit field used to specify the stylistic qualities of the
    font - in particular, it specifies to some operating systems whether the font is italic (bit 0),
    bold (bit 5) or regular (bit 6).

    This fix verifies that the ``fsSelection`` field is set correctly for the font style. If the
    font is not bold or italic, the regular bit is set. If the font is bold or italic, the regular
    bit is cleared.
    """

    def task(font: Font) -> bool:
        # If the font is not bold or italic, set it to regular
        if not (font.flags.is_bold or font.flags.is_italic or font.flags.is_regular):
            font.flags.set_regular()
            return True

        # If the font is bold or italic, set it to not regular
        if (font.flags.is_bold or font.flags.is_italic) and font.flags.is_regular:
            font.t_os_2.fs_selection.regular = False
            return True

        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("kern-table", cls=BaseCommand)
def fix_kern_table(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Fix the ``kern`` table by removing pairs that contain unmapped glyphs.

    fontbakery check id: com.google.fonts/check/kern_table

    Rationale:

    Even though all fonts should have their kerning implemented in the ``GPOS`` table, there may
    be kerning info at the ``kern`` table as well.

    Some applications such as MS PowerPoint require kerning info on the kern table. More
    specifically, they require a format 0 kern subtable from a kern table version 0 with only
    glyphs defined in the ``cmap`` table, which is the only one that Windows understands (and
    which is also the simplest and more limited of all the kern subtables).

    Google Fonts ingests fonts made for download and use on desktops, and does all web font
    optimizations in the serving pipeline (using libre libraries that anyone can replicate.)

    Ideally, TTFs intended for desktop users (and thus the ones intended for Google Fonts) should
    have both ``kern`` and ``GPOS`` tables.

    Given all of the above, we currently treat kerning on a v0 ``kern`` table as a good-to-have (
    but optional) feature.

    \b
    * Original proposal: legacy:check/066
    * See also: https://github.com/fonttools/fontbakery/issues/1675
    * See also: https://github.com/fonttools/fontbakery/issues/3148

    Fixing procedure:

    * Remove glyphs that are not defined in the ``cmap`` table from the ``kern`` table.

    """

    def task(font: Font) -> bool:
        if "kern" not in font.ttfont:
            logger.warning("No kerning table found.")
            return False
        return font.t_kern.remove_unmapped_glyphs()

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("italic-angle", cls=BaseCommand)
@click.option(
    "--min-slant",
    type=float,
    default=2.0,
    show_default=True,
    help="The minimum slant to consider a font italic.",
)
@click.option(
    "--mode",
    type=click.IntRange(1, 3),
    default=1,
    show_default=True,
    help="""Which attributes to set when the calculated italic angle is not 0.

\b
1: Only set the italic bits.
2: Only set the oblique bit.
3: Set the italic and oblique bits.
\n
""",
)
def fix_italic_angle(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Fixes the italic angle and related attributes in the font.

    The italic angle is recalculated as first step.

    The italic and oblique bits are then set based on the calculated italic angle and the provided
    mode.
    """
    from foundrytools_cli.lib.app.fix_italic_angle import run as run_fix_italic_angle

    def task(font: Font, min_slant: float = 2.0, mode: int = 1) -> bool:
        if mode not in {1, 2, 3}:
            raise ValueError("Invalid mode. Must be 1, 2, or 3.")

        italic, oblique = mode in {1, 3}, mode in {2, 3}

        result = run_fix_italic_angle(font, min_slant=min_slant, italic=italic, oblique=oblique)
        modified = False

        for k, v in result.items():
            if v["pass"]:
                logger.opt(colors=True).info(f"{k}: {v['old']} -> <green>OK</>")
            else:
                # If any of the checks failed, set the font as modified.
                modified = True
                logger.opt(colors=True).info(f"{k}: <red>{v['old']}</> -> <green>{v['new']}</>")

        return modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("legacy-accents", cls=BaseCommand)
def fix_legacy_accents(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Check that legacy accents aren't used in composite glyphs.

    fontbakery check id: com.google.fonts/check/legacy_accents

    Rationale:

    Legacy accents should not have anchors and should have positive width. They are often used
    independently of a letter, either as a placeholder for an expected combined mark+letter
    combination in macOS, or separately. For instance, U+00B4 (ACUTE ACCENT) is often mistakenly
    used as an apostrophe, U+0060 (GRAVE ACCENT) is used in Markdown to notify code blocks, and ^ is
    used as an exponential operator in maths.

    More info: https://github.com/googlefonts/fontbakery/issues/4310
    """
    from foundrytools_cli.lib.app import fix_legacy_accents as legacy_accents

    def task(font: Font) -> bool:
        for name in legacy_accents.zero_width_legacy_accents(font):
            logger.warning(f'Width of legacy accent "{name}" is zero; should be positive.')
        deleted = legacy_accents.run(font)
        if deleted:
            names = ", ".join(sorted(deleted))
            logger.info(f"Deleted {len(deleted)} legacy accents from GDEF table: {names}")
        return bool(deleted)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("nbsp-missing", cls=BaseCommand)
def fix_missing_nbsp(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Fixes the missing non-breaking space glyph by double mapping the space glyph.

    fontbakery check id: com.google.fonts/check/whitespace_glyphs

    Rationale:

    Font contains glyphs for whitespace characters?

    Fixing procedure:

    * Add a glyph for the missing ``nbspace`` character by double mapping the ``space`` character

    """

    def task(font: Font) -> bool:
        font.t_cmap.add_missing_nbsp()
        return font.t_cmap.is_modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("nbsp-width", cls=BaseCommand)
def fix_nbsp_width(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Fixes the width of the non-breaking space glyph to be the same as the space glyph.

    fontbakery check id: com.google.fonts/check/whitespace_widths

    Rationale:

    If the ``space`` and ``nbspace`` glyphs have different widths, then Google Workspace has
    problems with the font.

    The ``nbspace`` is used to replace the space character in multiple situations in documents;
    such as the space before punctuation in languages that do that. It avoids the punctuation to
    be separated from the last word and go to next line.

    This is automatic substitution by the text editors, not by fonts. It's also used by designers
    in text composition practice to create nicely shaped paragraphs. If the ``space`` and the
    ``nbspace`` are not the same width, it breaks the text composition of documents.

    Fixing procedure:

    * Check if ``nbspace`` and space glyphs have the same width. If not, correct ``nbspace``
        width to match the ``space`` width.

    """

    def task(font: Font) -> bool:
        best_cmap = font.ttfont.getBestCmap() or {}
        if 0x0020 not in best_cmap or 0x00A0 not in best_cmap:
            logger.warning(
                "The font has no space or no non-breaking space: use 'ftcli fix nbsp-missing' "
                "to map the non-breaking space to the space glyph"
            )
            return False
        return font.t_hmtx.fix_non_breaking_space_width()

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("monospace", cls=BaseCommand)
def fix_monospace(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Fix metadata in monospaced fonts

    fontbakery check id: com.google.fonts/check/monospace

    Rationale:

    There are various metadata in the OpenType spec to specify if a font is monospaced or not. If
        the font is not truly monospaced, then no monospaced metadata should be set (as sometimes
        they mistakenly are...)

    Requirements for monospace fonts:

    * ``post.isFixedPitch`` - "Set to 0 if the font is proportionally spaced, non-zero if the font
        is not proportionally paced (monospaced)"
        (https://www.microsoft.com/typography/otspec/post.htm)

    * ``hhea.advanceWidthMax`` must be correct, meaning no glyph's width value is greater.
        (https://www.microsoft.com/typography/otspec/hhea.htm)

    * ``OS/2.panose.bProportion`` must be set to 9 (monospace) on latin text fonts.

    * ``OS/2.panose.bSpacing`` must be set to 3 (monospace) on latin handwritten or latin symbol
        fonts.

    * Spec says: "The PANOSE definition contains ten digits each of which currently describes up to
        sixteen variations. Windows uses ``bFamilyType``, ``bSerifStyle`` and ``bProportion`` in the
        font mapper to determine family type. It also uses ``bProportion`` to determine if the font
        is monospaced."
        (https://www.microsoft.com/typography/otspec/os2.htm#pan,
        https://monotypecom-test.monotype.de/services/pan2)

    * ``OS/2.xAvgCharWidth`` must be set accurately. "OS/2.xAvgCharWidth is used when rendering
        monospaced fonts, at least by Windows GDI"
        (https://typedrawers.com/discussion/comment/15397/#Comment_15397)

    * ``CFF.cff.TopDictIndex[0].isFixedPitch`` must be set to ``True`` for CFF fonts.

    Fixing procedure:

    If the font is monospaced, then:

    * Set ``post.isFixedPitch`` to ``True`` (1)

    * Correct the ``hhea.advanceWidthMax`` value

    * Set the ``OS/2.panose.bProportion`` value to 9 or 3, according to the
        ``OS/2.panose.bFamilyType`` value

    * Set ``CFF.cff.TopDictIndex[0].isFixedPitch`` to ``True`` for CFF fonts
    """
    from foundrytools_cli.lib.app.fix_monospace import run as task

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


@cli.command("integer-ppem-if-hinted", cls=BaseCommand)
def fix_integer_ppm_if_hinted(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Sets the ``head.flags`` bit 3 to force integer ppem for hinted fonts.

    fontbakery check id: com.google.fonts/check/integer_ppem_if_hinted

    Rationale:

    Hinted fonts must have head table flag bit 3 set.

    Per https://docs.microsoft.com/en-us/typography/opentype/spec/head, bit 3 of Head::flags decides
    whether PPEM should be rounded. This bit should always be set for hinted fonts.

    Note:
    Bit 3 = Force ppem to integer values for all internal scaler math;

    Fixing procedure:

    * Check if the font is hinted by looking for the presence of the ``fpgm`` table.
    * Set the ``head.flags`` bit 3 to force integer ppem for hinted fonts.
    """

    def task(font: Font) -> bool:
        if font.ttfont.get("fpgm"):
            font.t_head.set_bit("flags", 3, True)
        return font.t_head.is_modified

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_ps = True
    runner.run()


@cli.command("nested-components", cls=BaseCommand)
def fix_nested_components(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Flatten nested components.

    fontbakery/fontspector check id: nested_components (found-nested-components)

    Rationale:

    There have been bugs rendering variable fonts with nested components (components that are
    themselves composite glyphs). Additionally, some static fonts with nested components have
    been reported to have rendering and printing issues.

    When building the font with fontmake, the problem can be fixed by adding this to the command
    line:

    ``--filter FlattenComponentsFilter``

    Fixing procedure:

    * Replace each component that references a composite glyph with that glyph's own
      components, combining offsets and transformations. Glyphs stay composite: nothing is
      decomposed, the outlines and the point numbering do not change.
    * In variable fonts, rebuild the ``gvar`` deltas of the flattened glyphs, so the outlines
      are unchanged at every location in the design space.
    * Glyphs that cannot be flattened exactly (components positioned by point matching, Apple
      scaled offsets with a transformation) are left unchanged and reported.
    """

    def task(font: Font) -> bool:
        flattened, skipped = font.t_glyf.flatten_components()
        for glyph_name, reason in sorted(skipped.items()):
            logger.warning(f"{glyph_name} not flattened: {reason}")
        if flattened:
            logger.opt(colors=True).info(
                f"Flattened nested components in: <lc>{', '.join(sorted(flattened))}</lc>"
            )
            return True
        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_ps = True
    runner.run()


@cli.command("overlaps-bit", cls=BaseCommand)
@click.option(
    "--only-set",
    "clear_unneeded",
    is_flag=True,
    flag_value=False,
    default=True,
    help="Only set the flag on glyphs with overlaps; leave it on glyphs without overlaps.",
)
@click.option(
    "--only-clear",
    "set_missing",
    is_flag=True,
    flag_value=False,
    default=True,
    help="Only clear the flag on glyphs without overlaps; do not set it on glyphs with overlaps.",
)
def fix_overlaps_bit(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Set the overlap flag on the glyphs with overlapping contours, and clear it on the others.

    fontbakery/fontspector check id: overlaps_bit (no-overlaps-bit, overlaps-bit-set)

    Rationale:

    Fonts whose glyphs contain overlapping paths should have the overlaps bit set correctly to
    avoid rendering errors (see https://github.com/google/fonts/issues/11120). This should
    normally be done by the font compiler, but some compilers do not correctly set the bit, or
    set it on every glyph.

    Fixing procedure:

    * Draw every glyph (components included) and compare its non-zero and even-odd fills: they
      differ when two contours wound in the same direction overlap. Variable fonts are checked at
      the default location and at the peak of every gvar region.
    * Set OVERLAP_SIMPLE (first point of simple glyphs) or OVERLAP_COMPOUND (first component of
      composite glyphs) on the glyphs with overlaps, and clear it on the others.
    """

    if not options["set_missing"] and not options["clear_unneeded"]:
        raise click.UsageError("--only-set and --only-clear cannot be used together.")

    def task(font: Font, set_missing: bool = True, clear_unneeded: bool = True) -> bool:
        flag_set, flag_cleared = font.t_glyf.fix_overlap_flags(
            set_missing=set_missing, clear_unneeded=clear_unneeded
        )
        if flag_set:
            logger.opt(colors=True).info(
                f"Overlap flag set on {len(flag_set)} glyphs: "
                f"<lc>{', '.join(sorted(flag_set))}</lc>"
            )
        if flag_cleared:
            logger.opt(colors=True).info(
                f"Overlap flag cleared on {len(flag_cleared)} glyphs: "
                f"<lc>{', '.join(sorted(flag_cleared))}</lc>"
            )
        return bool(flag_set or flag_cleared)

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_ps = True
    runner.run()


@cli.command("transformed-components", cls=BaseCommand)
def fix_transformed_components(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Decompose glyphs with transformed components.

    fontbakery check id: com.google.fonts/check/transformed_components

    Rationale:

    Some families have glyphs which have been constructed by using transformed components e.g.
    the 'u' being constructed from a flipped 'n'.

    From a designers point of view, this sounds like a win (less work). However, such approaches
    can lead to rasterization issues, such as having the 'u' not sitting on the baseline at
    certain sizes after running the font through ttfautohint.

    Other issues are outlines that end up reversed when only one dimension is flipped while the
    other isn't.

    As of July 2019, Marc Foley observed that ttfautohint assigns cvt values to transformed
    glyphs as if they are not transformed and the result is they render very badly, and that
    vttLib does not support flipped components.

    When building the font with fontmake, the problem can be fixed by adding this to the command
    line:

    ``--filter DecomposeTransformedComponentsFilter``

    Fixing procedure:

    * Decompose composite glyphs that have transformed components.

    """

    def task(font: Font) -> bool:
        decomposed_glyphs = font.t_glyf.decompose_transformed()
        if decomposed_glyphs:
            logger.info(
                f"Decomposed transformed components in the following glyphs: "
                f"{', '.join(decomposed_glyphs)}"
            )
            return True

        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.filter.filter_out_ps = True
    runner.filter.filter_out_variable = True
    runner.run()


@cli.command("unreachable-glyphs", cls=BaseCommand)
def fix_unreachable_glyphs(input_path: Path, **options: dict[str, Any]) -> None:
    """
    Remove unreachable glyphs from the font.

    fontbakery check id: com.google.fonts/check/unreachable_glyphs

    Rationale:

    Glyphs are either accessible directly through Unicode codepoints or through substitution rules.

    In Color Fonts, glyphs are also referenced by the COLR table. And mathematical fonts also
    reference glyphs via the MATH table.

    Any glyphs not accessible by these means are redundant and serve only to increase the font's
    file size.

    More info: https://github.com/fonttools/fontbakery/issues/3160

    Fixing procedure:

    * Remove glyphs that are not reachable by subsetting the font.

    """

    def task(font: Font) -> bool:
        removed_glyphs = font.remove_unused_glyphs()

        if removed_glyphs:
            logger.opt(colors=True).info(
                f"Removed glyphs: <lc>{', '.join(list(removed_glyphs))}</lc>"
            )
            return True

        return False

    runner = TaskRunner(input_path=input_path, task=task, **options)
    runner.run()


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
