"""Tests for setting the overlap flags (fontspector/fontbakery ``overlaps_bit``)."""

from io import BytesIO
from pathlib import Path

from click.testing import CliRunner
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from foundrytools_cli.__main__ import cli
from foundrytools_cli.lib import Font
from foundrytools_cli.lib.outlines.overlaps import (
    find_overlapping_glyphs,
    has_overlap_flag,
    set_overlap_flags,
)

ORDER = [".notdef", "overlap", "counter", "apart", "touching", "composite", "space"]


def _square(pen: TTGlyphPen, x0: int, y0: int, x1: int, y1: int, clockwise: bool = True) -> None:
    points = [(x0, y0), (x0, y1), (x1, y1), (x1, y0)]
    if not clockwise:
        points.reverse()
    pen.moveTo(points[0])
    for point in points[1:]:
        pen.lineTo(point)
    pen.closePath()


def _glyph(*squares: tuple) -> Glyph:
    pen = TTGlyphPen(None)
    for square in squares:
        _square(pen, *square)
    return pen.glyph()


def _build(variable: bool = False) -> TTFont:
    composite = Glyph()
    composite.numberOfContours = -1
    components = []
    for x in (0, 300):
        component = GlyphComponent()
        component.glyphName, component.x, component.y, component.flags = "apart", x, 0, 0
        components.append(component)
    composite.components = components
    glyphs = {
        ".notdef": _glyph((50, 0, 450, 700)),
        "overlap": _glyph((0, 0, 300, 300), (200, 200, 500, 500)),
        "counter": _glyph((0, 0, 400, 400), (100, 100, 300, 300, False)),
        "apart": _glyph((0, 0, 100, 100), (200, 0, 300, 100)),
        # Overlaps only at the wght maximum, where the second square moves left.
        "touching": _glyph((0, 0, 200, 200), (300, 0, 500, 200)),
        # Two copies of "apart", at x=0 and x=300: their squares touch but do not overlap.
        "composite": composite,
        "space": Glyph(),
    }
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(ORDER)
    fb.setupCharacterMap({0x20: "space"})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(dict.fromkeys(ORDER, (600, 0)))
    fb.setupHorizontalHeader(ascent=900, descent=-200)
    fb.setupNameTable({"familyName": "Overlaps", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    if variable:
        fb.setupFvar([("wght", 400, 400, 700, "Weight")], [])
        phantoms = [(0, 0)] * 4
        move = [(0, 0)] * 4 + [(-150, 0)] * 4
        fb.setupGvar({"touching": [TupleVariation({"wght": (0, 1, 1)}, move + phantoms)]})
    buf = BytesIO()
    fb.font.save(buf)
    buf.seek(0)
    return TTFont(buf)


def _flag_all(font: TTFont) -> None:
    glyf = font["glyf"]
    for name in ORDER:
        glyph = glyf[name]
        if glyph.isComposite():
            glyph.components[0].flags |= 0x0400
        elif glyph.numberOfContours > 0:
            glyph.flags[0] |= 0x40


def test_find_overlapping_glyphs_static() -> None:
    font = _build()
    # "composite" draws "apart" at x=0 and x=300: squares 200-300 and 300-400 only touch.
    assert find_overlapping_glyphs(font) == {"overlap"}


def test_find_overlapping_glyphs_checks_masters() -> None:
    assert find_overlapping_glyphs(_build(variable=True)) == {"overlap", "touching"}


def test_set_and_clear_flags() -> None:
    font = _build(variable=True)
    _flag_all(font)
    font["glyf"]["touching"].flags[0] &= ~0x40
    flag_set, flag_cleared = set_overlap_flags(font)
    assert flag_set == {"touching"}
    assert flag_cleared == {".notdef", "counter", "apart", "composite"}

    buf = BytesIO()
    font.save(buf)
    buf.seek(0)
    glyf = TTFont(buf)["glyf"]
    assert {name for name in ORDER if has_overlap_flag(glyf[name])} == {"overlap", "touching"}


def test_only_set() -> None:
    font = _build()
    _flag_all(font)
    assert set_overlap_flags(font, clear_unneeded=False) == (set(), set())


def test_font_wrapper_and_cli(tmp_path: Path) -> None:
    path = tmp_path / "Overlaps.ttf"
    font = _build()
    _flag_all(font)
    font.save(path)
    cleared = Font(path).t_glyf.fix_overlap_flags()[1]
    assert cleared == {".notdef", "counter", "apart", "touching", "composite"}

    out = tmp_path / "out"
    result = CliRunner().invoke(
        cli, ["fix", "overlaps-bit", str(path), "-out", str(out)], catch_exceptions=False
    )
    assert result.exit_code == 0, result.output
    glyf = TTFont(out / "Overlaps.ttf")["glyf"]
    assert {name for name in ORDER if has_overlap_flag(glyf[name])} == {"overlap"}

    # --only-clear leaves the missing flag of "overlap" alone: nothing to save.
    _build().save(path)
    out = tmp_path / "out2"
    result = CliRunner().invoke(
        cli, ["fix", "overlaps-bit", str(path), "--only-clear", "-out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert not (out / "Overlaps.ttf").exists()
