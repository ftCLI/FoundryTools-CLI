"""The operations of the ``ftcli otf`` commands (``recalc-stems`` and ``recalc-zones`` excepted)."""

from typing import Any

from foundrytools_cli.lib.app.otf_autohint import OTFAutohintError
from foundrytools_cli.lib.app.otf_autohint import run as otf_autohint
from foundrytools_cli.lib.app.otf_check_outlines import run as otf_check_outlines
from foundrytools_cli.lib.app.otf_dehint import run as otf_dehint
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
        "no_hint_sub",
        bool,
        default=False,
        flags=("-nh", "--no-hint-sub"),
        help="Suppress hint substitution.",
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
    no_hint_sub: bool,
    subroutinize: bool,
) -> OperationResult:
    """
    Autohint OpenType-PS fonts with ``afdko.otfautohint``.
    """
    result = OperationResult()
    result.info("Autohinting...")
    options: dict[str, Any] = {
        "allowChanges": allow_changes,
        "allowNoBlues": allow_no_blues,
        "noFlex": no_flex,
        "noHintSub": no_hint_sub,
        # otfautohint rounds the coordinates unless --decimal is passed.
        "roundCoords": not decimal,
    }
    try:
        otf_autohint(font, **options)
    except OTFAutohintError as e:
        result.error(f"Autohinting failed: {e}")
        return result
    if subroutinize:
        font.reload()  # DO NOT REMOVE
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


register(Operation(id="otf.autohint", run=_autohint, params=_AUTOHINT_PARAMS, cff_only=True))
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
register(Operation(id="otf.subr", run=_subr, cff_only=True))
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
