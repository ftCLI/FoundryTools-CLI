"""Flat x-height and cap height from straight segments (sxHeight, sCapHeight, x-height zone)."""

from io import BytesIO

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.app import otf_recalc_zones
from foundrytools_cli.lib.core.glyphs import measure_flat_edge


def _box(pen: T2CharStringPen, x0: int, y0: int, x1: int, y1: int) -> None:
    pen.moveTo((x0, y0))
    pen.lineTo((x0, y1))
    pen.lineTo((x1, y1))
    pen.lineTo((x1, y0))
    pen.closePath()


def _arch(pen: T2CharStringPen, x0: int, x1: int, top: int) -> None:
    """A contour from the baseline with a round top (an overshoot) at ``top``."""
    mid = (x0 + x1) // 2
    pen.moveTo((x0, 0))
    pen.lineTo((x0, top - 100))
    pen.curveTo((x0, top - 40), (mid - 60, top), (mid, top))
    pen.curveTo((mid + 60, top), (x1, top - 40), (x1, top - 100))
    pen.lineTo((x1, 0))
    pen.closePath()


def _build() -> Font:
    """
    An italic-like font: 'x' and 'o' have round tops at 515, 'u' has a round arch at 515 and a
    flat stem at 500, 'w' and 'y' are flat at 500; 'H' is flat at 700, 'O' round at 712.
    """
    drawings = {
        "x": lambda p: _arch(p, 20, 480, 515),
        "o": lambda p: _arch(p, 20, 480, 515),
        "u": lambda p: (_arch(p, 20, 300, 515), _box(p, 320, 0, 400, 500)),
        "w": lambda p: _box(p, 20, 0, 480, 500),
        "y": lambda p: _box(p, 20, 0, 480, 500),
        "H": lambda p: _box(p, 20, 0, 580, 700),
        "O": lambda p: _arch(p, 20, 580, 712),
    }
    order = [".notdef", *drawings]
    charstrings = {}
    for name in order:
        pen = T2CharStringPen(600, None)
        if name in drawings:
            drawings[name](pen)
        charstrings[name] = pen.getCharString()
    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({ord(n): n for n in drawings})
    fb.setupCFF("Test", {"FullName": "Test"}, charstrings, {})
    fb.setupHorizontalMetrics(dict.fromkeys(order, (600, 0)))
    fb.setupHorizontalHeader()
    fb.setupOS2(sxHeight=515, sCapHeight=712)
    fb.setupPost()
    fb.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    buffer = BytesIO()
    fb.font.save(buffer)
    buffer.seek(0)
    return Font(buffer)


def test_flat_edge_leaves_out_overshoots() -> None:
    font = _build()
    assert measure_flat_edge(font, "xou") == 500  # only the stem of 'u' is flat
    assert measure_flat_edge(font, "xo") is None
    assert measure_flat_edge(font, "H", "bottom") == 0


def test_x_height_and_cap_height() -> None:
    font = _build()
    assert font.calc_x_height() == 500  # not 515, the top of 'x'
    assert font.calc_cap_height() == 700


def test_x_height_zone_has_the_overshoot() -> None:
    font = _build()
    zones = {z.name: z for z in otf_recalc_zones.measure_zones(font)}
    assert (zones["x-height"].flat, zones["x-height"].overshoot) == (500, 515)
