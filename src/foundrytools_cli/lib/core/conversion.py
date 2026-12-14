"""Flavor and outline conversions of a :class:`~foundrytools_cli.lib.core.font.Font`."""

import logging
from typing import TYPE_CHECKING

from foundrytools_cli.lib import constants as const
from foundrytools_cli.lib.core.errors import FontConversionError
from foundrytools_cli.lib.outlines.otf_builder import build_otf
from foundrytools_cli.lib.outlines.ttf_builder import build_ttf

if TYPE_CHECKING:
    from foundrytools_cli.lib.core.font import Font

__all__ = [
    "ensure_notdef_first",
    "ensure_postscript_name",
    "to_otf",
    "to_sfnt",
    "to_ttf",
    "to_woff",
    "to_woff2",
]

logger = logging.getLogger(__name__)


def _rename_glyph_refs(obj: object, old: str, new: str, seen: set[int]) -> None:  # noqa: C901
    """Replace glyph name ``old`` with ``new`` throughout an OpenType layout object tree."""
    if id(obj) in seen:
        return
    seen.add(id(obj))
    if isinstance(obj, dict):
        if old in obj:
            obj[new] = obj.pop(old)
        for key, value in list(obj.items()):
            if value == old:
                obj[key] = new
            elif not isinstance(value, str):
                _rename_glyph_refs(value, old, new, seen)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            if value == old:
                obj[i] = new
            elif not isinstance(value, str):
                _rename_glyph_refs(value, old, new, seen)
    elif hasattr(obj, "__dict__"):
        _rename_glyph_refs(vars(obj), old, new, seen)


def to_woff(font: "Font") -> None:
    """
    Convert a font to WOFF.

    :raises FontConversionError: If the font is already a WOFF font.
    """
    if font.is_woff:
        raise FontConversionError("Font is already a WOFF font.")

    font.ttfont.flavor = const.WOFF_FLAVOR


def to_woff2(font: "Font") -> None:
    """
    Convert a font to WOFF2.

    :raises FontConversionError: If the font is already a WOFF2 font.
    """
    if font.is_woff2:
        raise FontConversionError("Font is already a WOFF2 font.")

    font.ttfont.flavor = const.WOFF2_FLAVOR


def to_sfnt(font: "Font") -> None:
    """
    Convert a font to SFNT.

    :raises FontConversionError: If the font is already a SFNT font.
    """
    if font.is_sfnt:
        raise FontConversionError("Font is already a SFNT font.")
    font.ttfont.flavor = None


def to_ttf(
    font: "Font",
    max_err: float = 1.0,
    reverse_direction: bool = True,
    correct_contours: bool = True,
) -> None:
    """
    Converts a PostScript font to TrueType.

    :param max_err: The maximum error allowed when converting the font to TrueType. Defaults to
        1.0.
    :type max_err: float
    :param reverse_direction: If ``True``, reverse the direction of the contours. Defaults to
        ``True``.
    :type reverse_direction: bool
    :param correct_contours: If ``True``, remove overlaps and tiny paths and correct the
        direction of the converted contours, dropping hinting. Defaults to ``True``.
    :type correct_contours: bool
    :raises FontConversionError: If the font is already a TrueType font or if the font is a
        variable font.
    """
    if font.is_tt:
        raise FontConversionError("Font is already a TrueType font.")
    if font.is_variable:
        raise FontConversionError("Conversion to TrueType is not supported for variable fonts.")

    build_ttf(font=font.ttfont, max_err=max_err, reverse_direction=reverse_direction)
    font._init_tables()
    if correct_contours:
        font.t_glyf.correct_contours(remove_hinting=True, ignore_errors=True)


def to_otf(
    font: "Font", tolerance: float = 1.0, correct_contours: bool = True, simplify: int = 0
) -> None:
    """
    Converts a TrueType font to PostScript.

    If the font has no PostScript name (name ID 6), it is built from the family and subfamily
    names. If glyph 0 is not named ``.notdef``, as CFF requires, it is renamed.

    :param tolerance: The tolerance value used to convert quadratic curves to cubic curves.
        Defaults to 1.0.
    :type tolerance: float
    :param correct_contours: If ``True``, correct the contours of the font by removing overlaps
        and tiny paths and correcting the direction of contours. Defaults to ``True``.
    :type correct_contours: bool
    :param simplify: Merge adjacent smooth cubic segments to reduce the number of nodes. The
        value is the maximum deviation of a merge, as a multiple of ``tolerance``; 0 (the
        default) disables it. Only used when ``correct_contours`` is ``True``.
    :type simplify: int
    :raises FontConversionError: If the font is already a PostScript font or if the font is a
        variable font.
    """
    if font.is_ps:
        raise FontConversionError("Font is already a PostScript font.")
    if font.is_variable:
        raise FontConversionError("Conversion to PostScript is not supported for variable fonts.")
    ensure_postscript_name(font)
    ensure_notdef_first(font)
    font.t_glyf.decompose_all()

    from foundrytools_cli.lib.outlines.qu2cu import quadratics_to_cubics

    charstrings = quadratics_to_cubics(
        font=font.ttfont,
        tolerance=tolerance,
        correct_contours=correct_contours,
        simplify=simplify,
    )
    build_otf(font=font.ttfont, charstrings_dict=charstrings)
    font._init_tables()

    font.t_os_2.recalc_avg_char_width()


def ensure_postscript_name(font: "Font") -> None:
    """
    Build the PostScript name (name ID 6) from the family and subfamily names if it is missing.

    :raises FontConversionError: If the font has no family name.
    """
    name_table = font.ttfont[const.T_NAME]
    if name_table.getDebugName(6):
        return
    family = name_table.getBestFamilyName()
    if not family:
        raise FontConversionError("Cannot build the PostScript name: the font has no family name.")
    subfamily = name_table.getBestSubFamilyName() or "Regular"
    ps_name = f"{family}-{subfamily}".replace(" ", "").replace(".", "_")
    logger.debug("Built missing PostScript name %r from the name table", ps_name)
    name_table.removeNames(nameID=6)
    name_table.addMultilingualName(
        {"en": ps_name}, ttFont=font.ttfont, nameID=6, windows=True, mac=True
    )


def ensure_notdef_first(font: "Font") -> None:  # noqa: C901
    """
    CFF requires glyph 0 to be named ``.notdef``, while TrueType fonts may name it freely.
    Rename glyph 0 (and every reference to it) when needed.
    """
    order = list(font.ttfont.getGlyphOrder())
    old = order[0]
    if old == ".notdef":
        return
    if ".notdef" in order:
        raise FontConversionError("The .notdef glyph is not the first glyph of the font.")
    new = ".notdef"
    order[0] = new
    font.ttfont.setGlyphOrder(order)

    glyf = font.ttfont[const.T_GLYF]
    glyf.glyphOrder = order
    glyf.glyphs = {(new if k == old else k): v for k, v in glyf.glyphs.items()}
    for tag in ("hmtx", "vmtx"):
        if tag in font.ttfont:
            metrics = font.ttfont[tag].metrics
            if old in metrics:
                metrics[new] = metrics.pop(old)
    if const.T_CMAP in font.ttfont:
        for subtable in font.ttfont[const.T_CMAP].tables:
            for code, name in subtable.cmap.items():
                if name == old:
                    subtable.cmap[code] = new
    for tag in ("GSUB", "GPOS", "GDEF"):
        if tag in font.ttfont:
            _rename_glyph_refs(font.ttfont[tag].table, old, new, set())
