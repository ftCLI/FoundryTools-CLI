"""
Find glyphs with overlapping contours and set the TrueType overlap flags to match.

The ``glyf`` table has two flags that tell the rasterizer a glyph has overlapping contours:
``OVERLAP_SIMPLE`` on the first point of a simple glyph and ``OVERLAP_COMPOUND`` on the first
component of a composite glyph. Some rasterizers (Apple's in particular) need them to render
overlaps without artifacts; on glyphs without overlaps they are useless. fontbakery/fontspector
(check ``overlaps_bit``) warn both when a glyph with overlaps lacks the flag and when a glyph
without overlaps has it.

A glyph overlaps when two contours wound in the same direction cover the same area: the non-zero
fill of its outline (components included) then differs from the even-odd fill. In variable fonts
the outline is checked at the default location and at the peak of every ``gvar`` region, as
fontspector checks it at the masters.
"""

from collections.abc import Iterable

import pathops
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import (
    OVERLAP_COMPOUND,
    Glyph,
    flagOverlapSimple,
)

__all__ = ["find_overlapping_glyphs", "has_overlap_flag", "set_overlap_flags"]

T_GLYF = "glyf"
T_GVAR = "gvar"
T_FVAR = "fvar"

# Area difference (square font units) below which the two fills are considered equal.
_AREA_TOLERANCE = 1.0

_Location = dict[str, float]


def _filled_area(path: pathops.Path, fill_type: pathops.FillType) -> float:
    filled = pathops.Path(fillType=fill_type)
    filled.addPath(path)
    filled.simplify(fix_winding=True)
    return abs(filled.area)


def path_has_overlaps(path: pathops.Path) -> bool:
    """Return True if the non-zero fill of the path differs from its even-odd fill."""
    non_zero = _filled_area(path, pathops.FillType.WINDING)
    even_odd = _filled_area(path, pathops.FillType.EVEN_ODD)
    return non_zero - even_odd > _AREA_TOLERANCE


def master_locations(font: TTFont) -> list[_Location | None]:
    """
    Return the normalized locations where outlines are checked: the default location and, in
    variable fonts, the peak of every ``gvar`` region (shared or private).
    """
    locations: list[_Location | None] = [None]
    if T_GVAR not in font or T_FVAR not in font:
        return locations
    axis_tags = [axis.axisTag for axis in font[T_FVAR].axes]
    seen: set[tuple[float, ...]] = set()
    for variations in font[T_GVAR].variations.values():
        for variation in variations:
            peak = tuple(variation.axes.get(tag, (0, 0, 0))[1] for tag in axis_tags)
            if any(peak) and peak not in seen:
                seen.add(peak)
                locations.append(dict(zip(axis_tags, peak, strict=True)))
    return locations


def find_overlapping_glyphs(font: TTFont, glyph_names: Iterable[str] | None = None) -> set[str]:
    """
    Return the glyphs whose outline overlaps at the default location or at any master.

    :param font: A TrueType font (static or variable).
    :type font: TTFont
    :param glyph_names: The glyphs to check. Defaults to all glyphs.
    :type glyph_names: Iterable[str] | None
    :return: The names of the glyphs with overlaps.
    :rtype: set[str]
    """
    names = list(glyph_names) if glyph_names is not None else font.getGlyphOrder()
    glyf = font[T_GLYF]
    pending = [name for name in names if glyf[name].numberOfContours != 0]
    overlapping: set[str] = set()
    for location in master_locations(font):
        glyph_set = font.getGlyphSet(location=location, normalized=True)
        for name in pending:
            if name in overlapping:
                continue
            path = pathops.Path()
            glyph_set[name].draw(path.getPen(glyphSet=glyph_set))
            if path_has_overlaps(path):
                overlapping.add(name)
    return overlapping


def has_overlap_flag(glyph: Glyph) -> bool:
    """Return True if the glyph has the ``OVERLAP_SIMPLE`` or ``OVERLAP_COMPOUND`` flag."""
    if glyph.isComposite():
        return any(c.flags & OVERLAP_COMPOUND for c in glyph.components)
    if glyph.numberOfContours > 0:
        return bool(glyph.flags[0] & flagOverlapSimple)
    return False


def _set_flag(glyph: Glyph, value: bool) -> None:
    if glyph.isComposite():
        for index, component in enumerate(glyph.components):
            if value and index == 0:
                component.flags |= OVERLAP_COMPOUND
            else:
                component.flags &= ~OVERLAP_COMPOUND
    elif glyph.numberOfContours > 0:
        if value:
            glyph.flags[0] |= flagOverlapSimple
        else:
            glyph.flags[0] &= ~flagOverlapSimple


def set_overlap_flags(
    font: TTFont, set_missing: bool = True, clear_unneeded: bool = True
) -> tuple[set[str], set[str]]:
    """
    Set the overlap flag on the glyphs with overlaps and clear it on the others.

    :param font: A TrueType font (static or variable).
    :type font: TTFont
    :param set_missing: Set the flag on glyphs with overlaps that lack it.
    :type set_missing: bool
    :param clear_unneeded: Clear the flag on glyphs without overlaps that have it.
    :type clear_unneeded: bool
    :return: The glyphs where the flag was set, and the glyphs where it was cleared.
    :rtype: tuple[set[str], set[str]]
    """
    glyf = font[T_GLYF]
    overlapping = find_overlapping_glyphs(font)
    flag_set: set[str] = set()
    flag_cleared: set[str] = set()
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.numberOfContours == 0:
            continue
        flagged = has_overlap_flag(glyph)
        if name in overlapping and not flagged and set_missing:
            _set_flag(glyph, True)
            flag_set.add(name)
        elif name not in overlapping and flagged and clear_unneeded:
            _set_flag(glyph, False)
            flag_cleared.add(name)
    return flag_set, flag_cleared
