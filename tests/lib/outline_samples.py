"""Sample outlines for the tests: fonts slanted so that most extrema are missing."""

import math
from pathlib import Path

from fontTools.misc.transform import Transform
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.roundingPen import RoundingPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from foundrytools_cli.lib.outlines.extremes import AddExtremesPen

SLANT = Transform().skew(math.radians(12), 0)


def slanted_ttf(source: Path, target: Path) -> Path:
    """A copy whose simple glyphs are slanted, so that most extrema are missing."""
    font = TTFont(source)
    glyph_set, glyf = font.getGlyphSet(), font["glyf"]
    for name in font.getGlyphOrder():
        if glyf[name].isComposite() or glyf[name].numberOfContours <= 0:
            continue
        pen = TTGlyphPen(None)
        glyph_set[name].draw(TransformPen(RoundingPen(pen), SLANT))
        glyf[name] = pen.glyph()
        glyf[name].recalcBounds(glyf)
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        glyph.recalcBounds(glyf)
        if glyph.numberOfContours:
            font["hmtx"][name] = (font["hmtx"][name][0], glyph.xMin)
    font.save(target)
    return target


def slanted_otf(source: Path, target: Path) -> Path:
    font = TTFont(source)
    glyph_set, charstrings = font.getGlyphSet(), font["CFF "].cff[0].CharStrings
    new = {}
    for name in font.getGlyphOrder():
        private = charstrings[name].private
        advance = font["hmtx"][name][0]
        width = None if advance == private.defaultWidthX else advance - private.nominalWidthX
        pen = T2CharStringPen(width, None)
        glyph_set[name].draw(TransformPen(RoundingPen(pen), SLANT))
        new[name] = pen.getCharString(private, charstrings[name].globalSubrs)
    for name, charstring in new.items():
        charstrings[name] = charstring
    font.save(target)
    return target


def missing_extrema(font: TTFont) -> int:
    glyph_set = font.getGlyphSet()
    missing = 0
    for name in font.getGlyphOrder():
        pen = AddExtremesPen(RecordingPen())
        pen.glyphSet = glyph_set
        glyph_set[name].draw(pen)
        missing += pen.added_points
    return missing
