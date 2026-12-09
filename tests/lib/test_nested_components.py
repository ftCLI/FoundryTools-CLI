"""Tests for flattening nested components (fontspector/fontbakery ``nested_components``)."""

from io import BytesIO

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import USE_MY_METRICS, Glyph, GlyphComponent
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.core.tables.glyf import GlyfTable
from foundrytools_cli.lib.outlines.components import (
    find_nested_components,
    flatten_nested_components,
)

GLYPH_ORDER = [".notdef", "A", "acute", "Aacute", "Aacute.alt", "deep", "pointmatch"]
WGHT = {"wght": (0.0, 1.0, 1.0)}
WGHT_MID = {"wght": (0.0, 0.5, 1.0)}


def _square(x0: int, y0: int, x1: int, y1: int) -> Glyph:
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x0, y1))
    pen.lineTo((x1, y1))
    pen.lineTo((x1, y0))
    pen.closePath()
    return pen.glyph()


def _composite(*components: tuple[str, int, int, list | None, int]) -> Glyph:
    glyph = Glyph()
    glyph.numberOfContours = -1
    glyph.components = []
    for name, x, y, transform, flags in components:
        component = GlyphComponent()
        component.glyphName = name
        component.x, component.y = x, y
        if transform is not None:
            component.transform = transform
        component.flags = flags
        glyph.components.append(component)
    return glyph


def _build(variable: bool) -> TTFont:
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(GLYPH_ORDER)
    fb.setupCharacterMap({0x41: "A", 0xB4: "acute", 0xC1: "Aacute"})
    pointmatch = _composite(("A", 0, 0, None, 0), ("acute", 0, 0, None, 0))
    del pointmatch.components[1].x, pointmatch.components[1].y
    pointmatch.components[1].firstPt, pointmatch.components[1].secondPt = 1, 0
    glyphs = {
        ".notdef": _square(50, 0, 450, 700),
        "A": _square(0, 0, 500, 700),
        "acute": _square(0, 0, 100, 150),
        "Aacute": _composite(("A", 0, 0, None, USE_MY_METRICS), ("acute", 200, 750, None, 0)),
        # Nested once, with a transformed composite component.
        "Aacute.alt": _composite(
            ("Aacute", 30, -20, [[0.8, 0.2], [-0.1, 0.9]], 0),
            ("acute", 400, 900, [[0.5, 0], [0, 0.5]], 0),
        ),
        # Nested twice.
        "deep": _composite(("Aacute.alt", 100, 0, None, USE_MY_METRICS), ("A", 600, 0, None, 0)),
        "pointmatch": pointmatch,
    }
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(dict.fromkeys(GLYPH_ORDER, (1200, 0)))
    fb.setupHorizontalHeader(ascent=900, descent=-200)
    fb.setupNameTable({"familyName": "Nested", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    if variable:
        fb.setupFvar([("wght", 400, 400, 700, "Weight")], [])

        def tv(axes: dict, deltas: list[tuple[int, int]]) -> TupleVariation:
            return TupleVariation(axes, deltas)

        phantoms = [(0, 0), (40, 0), (0, 0), (0, 0)]
        fb.setupGvar(
            {
                "A": [tv(WGHT, [(-10, 0), (-10, 20), (30, 20), (30, 0), *phantoms])],
                "acute": [tv(WGHT, [(0, 0), (0, 10), (15, 10), (15, 0), *phantoms])],
                "Aacute": [
                    tv(WGHT, [(0, 0), (20, 30), *phantoms]),
                    tv(WGHT_MID, [(0, 0), (-5, 8), *phantoms]),
                ],
                "Aacute.alt": [tv(WGHT, [(12, -6), (7, 3), *phantoms])],
                "deep": [
                    tv(WGHT, [(25, 0), (40, 0), *phantoms]),
                    tv({"wght": (0.0, 0.25, 1.0)}, [(3, 3), None, *phantoms]),
                ],
            }
        )
    buf = BytesIO()
    fb.font.save(buf)
    buf.seek(0)
    return TTFont(buf)


def _reload(font: TTFont) -> TTFont:
    buf = BytesIO()
    font.save(buf)
    buf.seek(0)
    return TTFont(buf)


def _outline(font: TTFont, name: str, location: dict | None) -> list:
    glyph_set = font.getGlyphSet(location=location)
    pen = DecomposingRecordingPen(glyph_set)
    glyph_set[name].draw(pen)
    return pen.value


def _assert_close(a: list, b: list, tolerance: float = 1.0) -> None:
    assert len(a) == len(b)
    for (op_a, pts_a), (op_b, pts_b) in zip(a, b, strict=True):
        assert op_a == op_b
        for pa, pb in zip(pts_a, pts_b, strict=True):
            assert abs(pa[0] - pb[0]) <= tolerance and abs(pa[1] - pb[1]) <= tolerance, (pa, pb)


@pytest.mark.parametrize("variable", [False, True])
def test_flatten_keeps_outlines(variable: bool) -> None:
    font = _build(variable)
    assert find_nested_components(font) == ["Aacute.alt", "deep"]
    locations = (
        [None, {"wght": 450}, {"wght": 550}, {"wght": 625}, {"wght": 700}] if variable else [None]
    )
    names = ("Aacute.alt", "deep")
    before = [(name, loc, _outline(font, name, loc)) for name in names for loc in locations]

    flattened, skipped = flatten_nested_components(font)
    assert flattened == {"Aacute.alt", "deep"}
    assert skipped == {}

    font = _reload(font)
    assert find_nested_components(font) == []
    glyf = font["glyf"]
    assert [c.glyphName for c in glyf["deep"].components] == ["A", "acute", "acute", "A"]
    # USE_MY_METRICS follows the component that carried it in the nested glyph only if the
    # outer component had it too: "deep" took its metrics from Aacute.alt, which had none.
    assert not any(c.flags & USE_MY_METRICS for c in glyf["deep"].components)
    for name, loc, outline in before:
        _assert_close(_outline(font, name, loc), outline)


def test_point_matching_is_skipped() -> None:
    font = _build(variable=False)
    glyf = font["glyf"]
    glyf["deep"].components[1].glyphName = "pointmatch"
    flattened, skipped = flatten_nested_components(font, ["deep"])
    assert "pointmatch" not in flattened
    assert "deep" in skipped
    assert "Aacute.alt" in flattened


def test_font_wrapper(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "nested.ttf"
    _build(variable=True).save(path)
    font = Font(path)
    assert font.t_glyf.flatten_components() == ({"Aacute.alt", "deep"}, {})
    assert font.t_glyf.is_modified


def test_duplicate_components_keep_gvar_consistent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    font = _build(variable=True)
    variations = font["gvar"].variations["Aacute"]  # decompile before changing the glyph
    glyph = font["glyf"]["Aacute"]
    dup = GlyphComponent()
    dup.__dict__.update(glyph.components[1].__dict__)
    glyph.components.append(dup)
    for variation in variations:
        c = variation.coordinates
        variation.coordinates = [*c[:2], c[1], *c[2:]]
    path = tmp_path / "dup.ttf"
    _reload(font).save(path)

    wrapped = Font(path)
    assert wrapped.t_glyf.remove_duplicate_components() == {"Aacute"}
    reloaded = _reload(wrapped.ttfont)
    assert len(reloaded["glyf"]["Aacute"].components) == 2
    for variation in reloaded["gvar"].variations["Aacute"]:
        assert len(variation.coordinates) == 2 + 4
    _outline(reloaded, "Aacute", {"wght": 700})


def test_duplicate_components_with_different_deltas_are_kept() -> None:
    font = _build(variable=True)
    variations = font["gvar"].variations["Aacute"]  # decompile before changing the glyph
    glyph = font["glyf"]["Aacute"]
    dup = GlyphComponent()
    dup.__dict__.update(glyph.components[1].__dict__)
    glyph.components.append(dup)
    for variation in variations:
        c = variation.coordinates
        variation.coordinates = [*c[:2], (99, 99), *c[2:]]
    font = _reload(font)
    assert GlyfTable(font).remove_duplicate_components() == set()
