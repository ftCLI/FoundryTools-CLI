"""The operations of the ``ftcli otf`` commands (``recalc-stems`` and ``recalc-zones`` excepted)."""

from typing import Any

from foundrytools_cli.lib.app.otf_autohint import OTFAutohintError
from foundrytools_cli.lib.app.otf_autohint import run as otf_autohint
from foundrytools_cli.lib.app.otf_check_outlines import run as otf_check_outlines
from foundrytools_cli.lib.app.otf_dehint import run as otf_dehint
from foundrytools_cli.lib.app.otf_fix_hintmasks import DEFAULT_TOLERANCE, FixHintmasksResult
from foundrytools_cli.lib.app.otf_fix_hintmasks import run as otf_fix_hintmasks
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.operations import Operation, OperationResult, Param, register

# The description of each operation is the docstring of the function that runs it.

_SUBROUTINIZE = Param(
    "subroutinize",
    bool,
    default=True,
    flags=("-subr/-no-subr", "--subroutinize/--no-subroutinize"),
    help="Subroutinize the font with ``cffsubr`` after processing.",
)

_DROP_HINTING_DATA = Param(
    "drop_hinting_data",
    bool,
    default=False,
    flags=("-dh", "--drop-hinting-data"),
    help="""
    Drop BlueValues, OtherBlues, FamilyBlues, FamilyOtherBlues, StdHW, StdVW, StemSnapH, and
    StemSnapV from the CFF Private dictionary.
    """,
)

_TOLERANCE = Param(
    "tolerance",
    int,
    default=DEFAULT_TOLERANCE,
    min=0,
    max=100,
    flags=("-t", "--tolerance"),
    help="""
    The maximum distance between the edges of two overlapping stems that are merged, in units per
    1000 units per em (scaled to the units per em of the font). 0 disables the merge.
    """,
)

_AUTOHINT_PARAMS = (
    Param(
        "allow_changes",
        bool,
        default=False,
        flags=("-ac", "--allow-changes"),
        help="Allow changes to the glyphs outlines.",
    ),
    Param(
        "allow_no_blues",
        bool,
        default=False,
        flags=("-nzs", "--no-zones-stems"),
        help="Allow the font to have no alignment zones nor stem widths.",
    ),
    Param(
        "decimal",
        bool,
        default=False,
        flags=("-d", "--decimal"),
        help="""
        Use decimal coordinates. By default, coordinates are rounded to integers (as in
        ``otfautohint``).
        """,
    ),
    Param(
        "no_flex",
        bool,
        default=False,
        flags=("-nf", "--no-flex"),
        help="Suppress generation of flex commands.",
    ),
    Param(
        "fix_hintmasks",
        bool,
        default=True,
        flags=("-fh/-no-fh", "--fix-hintmasks/--no-fix-hintmasks"),
        help="""
        After hinting, merge near-identical overlapping stems and restore the start hintmask
        before the last segment of a contour (see ``otf fix-hintmasks``).
        """,
    ),
    _SUBROUTINIZE,
)


def _subroutinize(font: Font, result: OperationResult, message: str) -> None:
    result.info(message)
    font.subroutinize()


def _autohint(  # noqa: PLR0913
    font: Font,
    allow_changes: bool,
    allow_no_blues: bool,
    decimal: bool,
    no_flex: bool,
    fix_hintmasks: bool,
    subroutinize: bool,
) -> OperationResult:
    """
    Autohint OpenType-PS fonts with ``afdko.otfautohint``.

    Variable fonts (``CFF2``) are skipped.
    """
    result = OperationResult()
    result.info("Autohinting...")
    options: dict[str, Any] = {
        "allowChanges": allow_changes,
        "allowNoBlues": allow_no_blues,
        "noFlex": no_flex,
        # otfautohint rounds the coordinates unless --decimal is passed.
        "roundCoords": not decimal,
    }
    try:
        otf_autohint(font, **options)
    except OTFAutohintError as e:
        result.error(f"Autohinting failed: {e}")
        return result
    if fix_hintmasks:
        _log_hintmasks(result, otf_fix_hintmasks(font))
    if subroutinize:
        font.reload()  # DO NOT REMOVE
        _subroutinize(font, result, "Subroutinizing...")
    result.modified = True
    return result


def _log_hintmasks(result: OperationResult, fixed: FixHintmasksResult) -> None:
    if fixed.merged:
        result.info(f"Overlapping stems merged in {len(fixed.merged)} glyphs")
    if fixed.closed:
        result.info(
            f"Start hintmask restored before the last segment in {len(fixed.closed)} glyphs"
        )


def _fix_hintmasks(font: Font, tolerance: int, subroutinize: bool) -> OperationResult:
    """
    Fix the hint replacement of hinted OpenType-PS fonts.

    Merges the near-identical overlapping stems that autohinters put on slightly tapered stems, so
    that the hints don't switch between them in the middle of a contour, and restores the start
    hintmask before the last segment of a contour when the two hintmasks place the start point with
    different stems. Both problems cause kinks and one-pixel steps on rasterizers that apply the
    hints in both directions (Windows). The outlines are not changed.

    Useful for fonts hinted by other tools: ``otf autohint`` applies it by default.
    """
    result = OperationResult()
    if not font.t_cff_.has_hints():
        result.info("The font has no hints")
        return result
    result.info("Fixing hintmasks...")
    fixed = otf_fix_hintmasks(font, tolerance=tolerance)
    if not fixed.modified:
        result.info("No glyphs were changed")
        return result
    _log_hintmasks(result, fixed)
    if subroutinize:
        font.reload()  # the charstrings were changed in memory
        _subroutinize(font, result, "Subroutinizing...")
    result.modified = True
    return result


def _dehint(font: Font, drop_hinting_data: bool, subroutinize: bool) -> OperationResult:
    """
    Dehint OpenType-PS fonts.
    """
    result = OperationResult()
    result.info("Dehinting font...")
    if not otf_dehint(font, drop_hinting_data=drop_hinting_data):
        result.info("The font has no hints")
        return result
    if subroutinize:
        _subroutinize(font, result, "Subroutinizing...")
    result.modified = True
    return result


def _subr(font: Font) -> OperationResult:
    """
    Subroutinize OpenType-PS fonts with ``cffsubr``.

    Variable fonts (``CFF2``) are skipped: when they have hints, ``cffsubr`` writes glyphs that
    can't be read.
    """
    result = OperationResult()
    result.info("Subroutinizing...")
    result.modified = font.subroutinize()
    return result


def _desubr(font: Font) -> OperationResult:
    """
    Desubroutinize OpenType-PS fonts with ``cffsubr``.
    """
    result = OperationResult()
    result.info("Desubroutinizing...")
    result.modified = font.desubroutinize()
    return result


def _check_outlines(font: Font, subroutinize: bool) -> OperationResult:
    """
    Check the outlines of OpenType-PS fonts with ``afdko.checkoutlinesufo``.
    """
    result = OperationResult()
    result.info("Checking outlines")
    if not otf_check_outlines(font):
        result.info("No outlines were changed")
        return result
    if subroutinize:
        _subroutinize(font, result, "Subroutinizing")
    result.modified = True
    return result


def _round_coordinates(font: Font, drop_hinting_data: bool, subroutinize: bool) -> OperationResult:
    """
    Round the coordinates of OpenType-PS fonts.
    """
    result = OperationResult()
    result.info("Rounding coordinates")
    rounded = font.t_cff_.round_coordinates(drop_hinting_data=drop_hinting_data)
    if not rounded:
        return result
    result.info(f"{len(rounded)} glyphs were modified")
    if subroutinize:
        _subroutinize(font, result, "Subroutinizing")
    result.modified = True
    return result


register(
    Operation(
        id="otf.autohint",
        run=_autohint,
        params=_AUTOHINT_PARAMS,
        cff_only=True,
        static_only=True,
        static_only_reason="variable font (CFF2), autohinting is only for static fonts",
    )
)
register(
    Operation(
        id="otf.dehint",
        run=_dehint,
        params=(_DROP_HINTING_DATA, _SUBROUTINIZE),
        cff_only=True,
        # CFF2 (variable) fonts are not supported.
        static_only=True,
    )
)
register(
    Operation(
        id="otf.fix-hintmasks",
        run=_fix_hintmasks,
        params=(_TOLERANCE, _SUBROUTINIZE),
        cff_only=True,
        # CFF2 (variable) fonts are not supported.
        static_only=True,
    )
)
register(
    Operation(
        id="otf.subr",
        run=_subr,
        cff_only=True,
        static_only=True,
        static_only_reason="variable font (CFF2), cffsubr can break its glyphs",
    )
)
register(Operation(id="otf.desubr", run=_desubr, cff_only=True))
register(
    Operation(
        id="otf.check-outlines",
        run=_check_outlines,
        params=(_SUBROUTINIZE,),
        cff_only=True,
        static_only=True,
    )
)
register(
    Operation(
        id="otf.round-coordinates",
        run=_round_coordinates,
        params=(_DROP_HINTING_DATA, _SUBROUTINIZE),
        cff_only=True,
        static_only=True,
    )
)
