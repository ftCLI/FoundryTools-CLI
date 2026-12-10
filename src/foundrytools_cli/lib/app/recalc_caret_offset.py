"""Recalculate ``hhea.caretOffset`` as ``makeotf`` does, without the AFDKO tools."""

import math

from fontTools.pens.basePen import BasePen
from fontTools.ttLib.ttGlyphSet import _TTGlyphSet

from foundrytools_cli.lib import Font

#: The glyphs ``makeotf`` measures, in order of preference: O, Osmall, zerooldstyle.
CARET_OFFSET_CODEPOINTS = (0x004F, 0xF76F, 0xF730)


class _UprightEdgesPen(BasePen):
    """
    Collects the leftmost and rightmost on-curve point of a glyph shown upright, that is, with
    its points sheared by the italic angle. Like ``makeotf``, only the end points of segments are
    measured; quadratic curves are split at their implied on-curve points.
    """

    def __init__(self, glyph_set: _TTGlyphSet, tangent: float) -> None:
        super().__init__(glyph_set)
        self.tangent = tangent
        self.left = math.inf
        # makeotf starts from 0 too: a glyph lying left of its origin has a right edge of 0.
        self.right = 0.0

    def _check(self, point: tuple[float, float]) -> None:
        x = point[0] - point[1] * self.tangent
        self.left = min(self.left, x)
        self.right = max(self.right, x)

    def _moveTo(self, pt: tuple[float, float]) -> None:
        self._check(pt)

    def _lineTo(self, pt: tuple[float, float]) -> None:
        self._check(pt)

    def _curveToOne(
        self, pt1: tuple[float, float], pt2: tuple[float, float], pt3: tuple[float, float]
    ) -> None:
        self._check(pt3)


def _round(value: float) -> int:
    """Round half away from zero, as the ``RND`` macro of ``makeotf``."""
    return int(value + 0.5) if value > 0 else int(value - 0.5)


def calc_caret_offset(font: Font) -> int:
    """
    Calculate the caret offset of a font with the method of ``makeotf`` (``calcCaretOffset`` in
    ``hotconv/hhea.c``): the glyph O (or Osmall, or zerooldstyle) is sheared upright by the italic
    angle of the ``post`` table, and the offset is ``a - (a + b) / 2``, where ``a`` and ``b`` are
    its left and right side bearings. Upright fonts, and fonts without those glyphs, get 0.

    :param font: The font to measure.
    :type font: Font
    :return: The caret offset.
    :rtype: int
    """
    italic_angle = font.ttfont["post"].italicAngle
    if italic_angle == 0:
        return 0
    cmap = font.ttfont.getBestCmap() or {}
    glyph_name = next(
        (cmap[codepoint] for codepoint in CARET_OFFSET_CODEPOINTS if codepoint in cmap), None
    )
    if glyph_name is None:
        return 0

    glyph_set = font.ttfont.getGlyphSet()
    glyph = glyph_set[glyph_name]
    pen = _UprightEdgesPen(glyph_set, math.tan(math.radians(-italic_angle)))
    glyph.draw(pen)
    if pen.left == math.inf:
        return 0

    left_side_bearing = pen.left
    right_side_bearing = glyph.width - pen.right
    return _round(left_side_bearing - (left_side_bearing + right_side_bearing) / 2)


def run(font: Font) -> int:
    """
    Recalculate the ``hhea.caretOffset`` value as ``makeotf`` does (see
    :func:`calc_caret_offset`) and set it in the font.

    :param font: The font to update.
    :type font: Font
    :return: The recalculated caret offset, also set in the font.
    :rtype: int
    """
    calculated_offset = calc_caret_offset(font)
    font.t_hhea.caret_offset = calculated_offset
    return calculated_offset
